import csv
import io
import json
import re
import uuid
from collections.abc import Iterator
from datetime import UTC, datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, File, Header, Query, UploadFile
from fastapi.responses import StreamingResponse
from sqlalchemy import select, update

from app.api.deps import MANAGERS, Context, Ctx, Paging, require
from app.core.config import get_settings
from app.core.errors import Forbidden, Invalid
from app.database.session import SessionLocal
from app.models import Activity, AssignmentHistory, CrmSyncLog, DataSource, Lead, User
from app.pipelines import extract
from app.pipelines.runner import create_run, file_key
from app.repositories.leads import LeadFilter, lead_query
from app.schemas.common import Message, Paged
from app.schemas.crm import ActivityOut, AssignIn, LeadBulk, LeadIn, LeadOut, LeadPatch, NoteIn
from app.schemas.ops import PipelineRunOut, SyncLogOut
from app.services import leads as service
from app.services.audit import audit, log_activity
from app.services.crm import push_lead
from app.services.routing import reassign, route_leads
from app.services.scoring import score_leads

router = APIRouter(prefix="/leads", tags=["Leads"])
Writer = Annotated[Ctx, Depends(require("leads:write"))]
Filters = Annotated[LeadFilter, Depends()]
EXPORT = ("first_name", "last_name", "email", "job_title", "company_name", "phone", "website", "industry", "company_size", "location",
          "annual_revenue_range", "source", "status", "score", "classification", "data_quality", "created_at", "notes")


@router.get("", response_model=Paged[LeadOut])
def list_leads(ctx: Context, page: Paging, filters: Filters):
    return page.paginate(ctx.db, lead_query(ctx.ws, filters))


@router.post("", status_code=201, response_model=LeadOut)
def create(body: LeadIn, ctx: Writer):
    lead = service.create_lead(ctx.db, ctx.ws, body.model_dump(exclude={"source"}, exclude_none=True), source=body.source, user_id=ctx.user.id)
    ctx.db.commit()
    return ctx.get(Lead, lead.id)


def _cell(value: Any) -> str:
    """Neutralise spreadsheet formulas in exported text."""
    text = "" if value is None else str(value)
    return f"'{text}" if text[:1] in "=+-@\t\r" and text and not re.fullmatch(r"\+?\d+", text) else text


@router.get("/export")
def export(ctx: Context, filters: Filters):
    """Stream the filtered leads as CSV."""
    query = lead_query(ctx.ws, filters).execution_options(yield_per=500)

    def stream() -> Iterator[str]:
        buffer = io.StringIO()
        writer = csv.writer(buffer)
        writer.writerow(EXPORT)
        with SessionLocal() as db:
            for lead in db.scalars(query):
                writer.writerow([_cell(getattr(lead, f)) for f in EXPORT])
                if buffer.tell() > 32_768:
                    yield buffer.getvalue()
                    buffer.seek(0)
                    buffer.truncate()
        yield buffer.getvalue()

    audit(ctx.db, ctx.ws, ctx.user.id, "leads.exported", "lead")
    ctx.db.commit()
    return StreamingResponse(stream(), media_type="text/csv", headers={
        "Content-Disposition": f'attachment; filename="leads-{datetime.now(UTC):%Y%m%d}.csv"'})


@router.post("/import", status_code=202, response_model=PipelineRunOut)
def import_leads(ctx: Writer, file: Annotated[UploadFile, File()], idempotency_key: Annotated[str | None, Header(max_length=100)] = None):
    """Upload a CSV or JSON file. Processing runs in the background; poll the returned run."""
    limit = get_settings().max_upload_mb * 1024 * 1024
    content = file.file.read(limit + 1)
    if len(content) > limit:
        raise Invalid(f"The file is larger than {get_settings().max_upload_mb} MB")
    name = re.sub(r"[^\w.\- ]", "_", (file.filename or "upload").rsplit("/", 1)[-1])[:100]
    kind = "json" if name.lower().endswith(".json") else "csv" if name.lower().endswith((".csv", ".txt")) else None
    if not kind:
        raise Invalid("Upload a .csv or .json file")
    rows = json.loads(json.dumps(extract.read_json(content) if kind == "json" else extract.read_csv(content)).replace("\\u0000", ""))
    source = ctx.db.scalar(select(DataSource).where(DataSource.workspace_id == ctx.ws, DataSource.type == kind).limit(1))
    run, _ = create_run(ctx.db, ctx.ws, name=f"{kind.upper()} import: {name}", source_type=kind, payload={"rows": rows}, source=source,
                        trigger="upload", idempotency_key=file_key(content, idempotency_key))
    audit(ctx.db, ctx.ws, ctx.user.id, "leads.imported", "pipeline_run", run.id, rows=len(rows))
    ctx.db.commit()
    ctx.db.refresh(run)
    return run


@router.post("/bulk", response_model=Message)
def bulk(body: LeadBulk, ctx: Writer):
    needs_manager = body.action in ("assign", "auto_route", "delete")
    if needs_manager and ctx.member.role not in MANAGERS:
        raise Forbidden("Only managers can run this bulk action")
    leads = list(ctx.db.scalars(select(Lead).where(Lead.workspace_id == ctx.ws, Lead.id.in_(body.lead_ids))))
    count = len(leads)
    if body.action == "assign":
        for lead in leads:
            reassign(ctx.db, lead, body.user_id, ctx.user.id, ctx.user.full_name)
    elif body.action == "auto_route":
        count = route_leads(ctx.db, ctx.ws, leads)
    elif body.action == "status":
        if not body.status:
            raise Invalid("status is required")
        ctx.db.execute(update(Lead).where(Lead.workspace_id == ctx.ws, Lead.id.in_([x.id for x in leads])).values(status=body.status))
        for lead in leads:
            log_activity(ctx.db, ctx.ws, "status_change", f"Status set to {body.status}", lead_id=lead.id, account_id=lead.account_id, user_id=ctx.user.id)
    elif body.action == "score":
        score_leads(ctx.db, ctx.ws, [x.id for x in leads], "bulk")
    else:
        for lead in leads:
            ctx.db.delete(lead)
    audit(ctx.db, ctx.ws, ctx.user.id, f"leads.bulk_{body.action}", "lead", count=count)
    ctx.db.commit()
    return {"message": f"{count} lead(s) updated" if body.action != "delete" else f"{count} lead(s) deleted"}


@router.get("/{lead_id}", response_model=LeadOut)
def read(lead_id: uuid.UUID, ctx: Context):
    return ctx.get(Lead, lead_id)


@router.patch("/{lead_id}", response_model=LeadOut)
def patch(lead_id: uuid.UUID, body: LeadPatch, ctx: Writer):
    lead = service.update_lead(ctx.db, ctx.get(Lead, lead_id), body.model_dump(exclude_unset=True), ctx.user.id)
    ctx.db.commit()
    return ctx.get(Lead, lead.id)


@router.delete("/{lead_id}", status_code=204)
def delete(lead_id: uuid.UUID, ctx: Annotated[Ctx, Depends(require("leads:delete"))]):
    lead = ctx.get(Lead, lead_id)
    ctx.db.delete(lead)
    audit(ctx.db, ctx.ws, ctx.user.id, "lead.deleted", "lead", lead_id)
    ctx.db.commit()


@router.post("/{lead_id}/assign", response_model=LeadOut)
def assign(lead_id: uuid.UUID, body: AssignIn, ctx: Annotated[Ctx, Depends(require("leads:assign"))]):
    lead = ctx.get(Lead, lead_id)
    reassign(ctx.db, lead, body.user_id, ctx.user.id, ctx.user.full_name)
    ctx.db.commit()
    ctx.db.expire_all()
    return ctx.get(Lead, lead_id)


@router.post("/{lead_id}/enrich", response_model=Message)
def enrich(lead_id: uuid.UUID, ctx: Writer):
    """Fill gaps from verified account data. For new facts, run the research agent."""
    lead = ctx.get(Lead, lead_id)
    filled = service.enrich_from_account(ctx.db, lead)
    if filled:
        score_leads(ctx.db, ctx.ws, [lead.id], "enrichment")
    ctx.db.commit()
    names = ", ".join(f.replace("_", " ") for f in filled)
    return {"message": f"Filled in: {names}" if filled else "The account has no extra data for this lead", "details": {"filled": filled}}


@router.post("/{lead_id}/crm-sync", response_model=Message)
def sync(lead_id: uuid.UUID, ctx: Annotated[Ctx, Depends(require("crm:write"))]):
    result = push_lead(ctx.db, ctx.workspace, ctx.get(Lead, lead_id), approved=True, note=f"Requested by {ctx.user.full_name}")
    audit(ctx.db, ctx.ws, ctx.user.id, "crm.lead_pushed", "lead", lead_id, mode=result["mode"])
    ctx.db.commit()
    return {"message": f"Lead {result['operation']} in {'HubSpot' if result['mode'] == 'live' else 'the demo CRM'}", "details": result}


@router.get("/{lead_id}/activities", response_model=Paged[ActivityOut])
def activities(lead_id: uuid.UUID, ctx: Context, page: Paging, kind: Literal["all", "note"] = "all"):
    ctx.get(Lead, lead_id)
    query = select(Activity).where(Activity.workspace_id == ctx.ws, Activity.lead_id == lead_id)
    if kind == "note":
        query = query.where(Activity.type == "note")
    return page.paginate(ctx.db, query.order_by(Activity.occurred_at.desc()))


@router.post("/{lead_id}/notes", status_code=201, response_model=ActivityOut)
def add_note(lead_id: uuid.UUID, body: NoteIn, ctx: Writer):
    lead = ctx.get(Lead, lead_id)
    note = log_activity(ctx.db, ctx.ws, "note", "Note added", lead_id=lead.id, account_id=lead.account_id, user_id=ctx.user.id, description=body.text)
    lead.last_activity_at = datetime.now(UTC)
    ctx.db.commit()
    ctx.db.refresh(note)
    return note


@router.get("/{lead_id}/assignments")
def assignments(lead_id: uuid.UUID, ctx: Context) -> list[dict[str, Any]]:
    """Who had this lead, and the routing reason for each change."""
    ctx.get(Lead, lead_id)
    history = ctx.db.scalars(select(AssignmentHistory).where(
        AssignmentHistory.workspace_id == ctx.ws, AssignmentHistory.lead_id == lead_id).order_by(AssignmentHistory.created_at.desc())).all()
    ids = {u for a in history for u in (a.from_user_id, a.to_user_id) if u}
    names: dict[uuid.UUID | None, str] = {row[0]: row[1] for row in ctx.db.execute(select(User.id, User.full_name).where(User.id.in_(ids)))}
    return [{"id": a.id, "created_at": a.created_at, "from": names.get(a.from_user_id), "to": names.get(a.to_user_id), "rule": a.rule_name, "reason": a.reason}
            for a in history]


@router.get("/{lead_id}/crm-history", response_model=list[SyncLogOut])
def crm_history(lead_id: uuid.UUID, ctx: Context, limit: Annotated[int, Query(ge=1, le=200)] = 50):
    lead = ctx.get(Lead, lead_id)
    match = CrmSyncLog.local_id == lead.id
    if lead.external_crm_id:
        match = match | ((CrmSyncLog.external_id == lead.external_crm_id) & (CrmSyncLog.object_type == "leads"))
    return ctx.db.scalars(select(CrmSyncLog).where(CrmSyncLog.workspace_id == ctx.ws, match).order_by(CrmSyncLog.created_at.desc()).limit(limit)).all()
