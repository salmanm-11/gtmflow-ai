"""Pipelines, CRM integration, webhooks, notifications and settings."""

import json
import uuid
from datetime import UTC, datetime, timedelta
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Header, Request
from sqlalchemy import func, or_, select, update
from sqlalchemy.dialects.postgresql import distinct_on

from app.api.deps import Context, Ctx, Db, Paging, require
from app.core.config import get_settings
from app.core.errors import AppError, Invalid, NotFound, Unauthorized
from app.core.security import derive_webhook_secret, verify_hubspot_v3, verify_payload
from app.models import AuditLog, CrmSyncLog, DataSource, Notification, PipelineError, PipelineRun, User, Workspace
from app.pipelines.extract import assert_public_url
from app.pipelines.runner import create_run, retry_run, start_source
from app.schemas.common import Message, Paged
from app.schemas.ops import (
    CrmConfig,
    NotificationOut,
    NotificationPrefs,
    PipelineErrorOut,
    PipelineRunIn,
    PipelineRunOut,
    SourceIn,
    SourceOut,
    SyncLogOut,
)
from app.services import webhooks
from app.services.ai import is_live
from app.services.audit import audit
from app.services.crm import DEFAULT_CONFIG, get_adapter, get_integration, mappings, retry_failed
from app.services.notifications import EVENTS, notification_settings, notify

router = APIRouter()
Runner = Annotated[Ctx, Depends(require("pipelines:run"))]
IntegrationAdmin = Annotated[Ctx, Depends(require("integrations:manage"))]
Admin = Annotated[Ctx, Depends(require("workspace:manage"))]
Key = Annotated[str | None, Header(alias="Idempotency-Key", max_length=100)]


# --- pipelines ---
@router.get("/pipelines/sources", tags=["Data pipelines"])
def sources(ctx: Context) -> list[dict[str, Any]]:
    latest = {r.data_source_id: r for r in ctx.db.scalars(select(PipelineRun).where(PipelineRun.workspace_id == ctx.ws)
              .ext(distinct_on(PipelineRun.data_source_id)).order_by(PipelineRun.data_source_id, PipelineRun.created_at.desc()))}
    return [{**SourceOut.model_validate(s).model_dump(), "last_run": PipelineRunOut.model_validate(latest[s.id]) if s.id in latest else None}
            for s in ctx.db.scalars(select(DataSource).where(DataSource.workspace_id == ctx.ws).order_by(DataSource.name))]


def _source_values(body: SourceIn) -> dict[str, Any]:
    config: dict[str, Any] = {}
    if body.type == "rest_api":
        if not body.url:
            raise Invalid("A REST source needs a URL")
        assert_public_url(body.url)
        config = {"url": body.url, "since_param": body.since_param or "updated_since"}
    elif body.type == "synthetic":
        config = {"count": body.count or 50, "seed": int(datetime.now(UTC).timestamp()) % 100_000}
    return {"name": body.name, "type": body.type, "config": config, "enabled": body.enabled, "schedule_minutes": body.schedule_minutes,
            "next_run_at": datetime.now(UTC) + timedelta(minutes=body.schedule_minutes) if body.schedule_minutes else None}


def _unique_name(ctx: Ctx, name: str, current: uuid.UUID | None = None) -> None:
    clash = ctx.db.scalar(select(DataSource.id).where(DataSource.workspace_id == ctx.ws, DataSource.name == name))
    if clash and clash != current:
        raise Invalid("Another data source already uses this name")


@router.post("/pipelines/sources", status_code=201, response_model=SourceOut, tags=["Data pipelines"])
def create_source(body: SourceIn, ctx: Runner):
    _unique_name(ctx, body.name)
    source = DataSource(workspace_id=ctx.ws, **_source_values(body))
    ctx.db.add(source)
    ctx.db.commit()
    ctx.db.refresh(source)
    return source


@router.put("/pipelines/sources/{source_id}", response_model=SourceOut, tags=["Data pipelines"])
def update_source(source_id: uuid.UUID, body: SourceIn, ctx: Runner):
    source = ctx.get(DataSource, source_id, "Data source")
    if source.type != body.type:
        raise Invalid("The type of a data source cannot be changed")
    _unique_name(ctx, body.name, source.id)
    values = _source_values(body)
    if source.type == "synthetic":
        values["config"]["seed"] = source.config.get("seed", 1)
    for key, value in values.items():
        setattr(source, key, value)
    ctx.db.commit()
    ctx.db.refresh(source)
    return source


@router.delete("/pipelines/sources/{source_id}", status_code=204, tags=["Data pipelines"])
def delete_source(source_id: uuid.UUID, ctx: Runner):
    source = ctx.get(DataSource, source_id, "Data source")
    if source.type in ("csv", "json", "webhook"):
        raise Invalid("Built-in data sources cannot be deleted")
    ctx.db.delete(source)
    ctx.db.commit()


@router.post("/pipelines/run", status_code=202, response_model=PipelineRunOut, tags=["Data pipelines"])
def run_pipeline(body: PipelineRunIn, ctx: Runner, idempotency_key: Key = None):
    run = start_source(ctx.db, ctx.get(DataSource, body.source_id, "Data source"), trigger="manual", idempotency_key=idempotency_key)
    ctx.db.commit()
    ctx.db.refresh(run)
    return run


@router.get("/pipelines/history", response_model=Paged[PipelineRunOut], tags=["Data pipelines"])
def history(ctx: Context, page: Paging, status: str | None = None, source_id: uuid.UUID | None = None):
    query = select(PipelineRun).where(PipelineRun.workspace_id == ctx.ws)
    if status:
        query = query.where(PipelineRun.status == status)
    if source_id:
        query = query.where(PipelineRun.data_source_id == source_id)
    return page.paginate(ctx.db, query.order_by(PipelineRun.created_at.desc()))


@router.get("/pipelines/{run_id}", response_model=PipelineRunOut, tags=["Data pipelines"])
def read_run(run_id: uuid.UUID, ctx: Context):
    return ctx.get(PipelineRun, run_id, "Pipeline run")


@router.get("/pipelines/{run_id}/errors", response_model=Paged[PipelineErrorOut], tags=["Data pipelines"])
def run_errors(run_id: uuid.UUID, ctx: Context, page: Paging, kind: str | None = None):
    ctx.get(PipelineRun, run_id, "Pipeline run")
    query = select(PipelineError).where(PipelineError.workspace_id == ctx.ws, PipelineError.run_id == run_id)
    if kind:
        query = query.where(PipelineError.kind == kind)
    return page.paginate(ctx.db, query.order_by(PipelineError.row_number))


@router.post("/pipelines/{run_id}/retry", status_code=202, response_model=PipelineRunOut, tags=["Data pipelines"])
def retry_pipeline(run_id: uuid.UUID, ctx: Runner):
    run = ctx.get(PipelineRun, run_id, "Pipeline run")
    if run.is_synthetic:
        raise Invalid("Sample history cannot be retried")
    retry_run(ctx.db, run)
    ctx.db.commit()
    ctx.db.refresh(run)
    return run


# --- HubSpot ---
@router.get("/integrations/hubspot", tags=["CRM integration"])
def hubspot(ctx: Context) -> dict[str, Any]:
    integration, live = get_integration(ctx.db, ctx.ws), is_live(ctx.workspace)
    ctx.db.commit()
    counts = {row[0]: row[1] for row in ctx.db.execute(select(CrmSyncLog.operation, func.count()).where(
        CrmSyncLog.workspace_id == ctx.ws).group_by(CrmSyncLog.operation))}
    open_failures = ctx.db.scalar(select(func.count()).select_from(CrmSyncLog).where(
        CrmSyncLog.workspace_id == ctx.ws, CrmSyncLog.operation == "failed", CrmSyncLog.resolved_at.is_(None)))
    s = get_settings()
    return {"mode": "live" if live else "demo", "configured": bool(s.hubspot_access_token) if live else True, "status": integration.status,
            "last_sync_at": integration.last_sync_at, "last_error": integration.last_error, "open_failures": open_failures,
            "synced": sum(counts.get(k, 0) for k in ("created", "updated", "conflict")), "webhooks_configured": live and bool(s.hubspot_client_secret),
            "config": DEFAULT_CONFIG | integration.config | {"mappings": mappings(integration, live)}}


@router.put("/integrations/hubspot", response_model=Message, tags=["CRM integration"])
def save_hubspot(body: CrmConfig, ctx: IntegrationAdmin):
    integration = get_integration(ctx.db, ctx.ws)
    integration.config = integration.config | body.model_dump()
    audit(ctx.db, ctx.ws, ctx.user.id, "crm.configured", "integration", integration.id, write_enabled=body.write_enabled)
    ctx.db.commit()
    return {"message": "CRM settings saved"}


@router.post("/integrations/hubspot/test", tags=["CRM integration"])
def test_hubspot(ctx: IntegrationAdmin) -> dict[str, Any]:
    integration = get_integration(ctx.db, ctx.ws)
    try:
        message, ok = get_adapter(ctx.db, ctx.workspace).test(), True
    except AppError as exc:
        message, ok = exc.message, False
    integration.status, integration.last_error = ("connected", None) if ok else ("error", message)
    ctx.db.commit()
    return {"ok": ok, "message": message, "mode": "live" if is_live(ctx.workspace) else "demo"}


@router.post("/integrations/hubspot/sync", status_code=202, response_model=PipelineRunOut, tags=["CRM integration"])
def sync_hubspot(ctx: Runner, idempotency_key: Key = None):
    """Queue an incremental synchronization and return the run to follow."""
    source = ctx.db.scalar(select(DataSource).where(DataSource.workspace_id == ctx.ws, DataSource.type == "hubspot").limit(1))
    run, _ = create_run(ctx.db, ctx.ws, name="HubSpot CRM sync", source_type="hubspot", payload={}, source=source, idempotency_key=idempotency_key)
    ctx.db.commit()
    ctx.db.refresh(run)
    return run


@router.get("/integrations/hubspot/logs", response_model=Paged[SyncLogOut], tags=["CRM integration"])
def sync_logs(ctx: Context, page: Paging, operation: str | None = None, object_type: str | None = None):
    query = select(CrmSyncLog).where(CrmSyncLog.workspace_id == ctx.ws)
    if operation:
        query = query.where(CrmSyncLog.operation == operation)
    if object_type:
        query = query.where(CrmSyncLog.object_type == object_type)
    return page.paginate(ctx.db, query.order_by(CrmSyncLog.created_at.desc(), CrmSyncLog.id))


@router.post("/integrations/hubspot/retry-failed", response_model=Message, tags=["CRM integration"])
def retry_sync(ctx: Runner):
    result = retry_failed(ctx.db, ctx.workspace)
    return {"message": f"{result['resolved']} of {result['retried']} failed record(s) resolved", "details": result}


# --- webhooks ---
@router.post("/webhooks/hubspot", tags=["Webhooks"])
async def hubspot_webhook(request: Request, db: Db, x_hubspot_signature_v3: Annotated[str, Header()] = "",
                          x_hubspot_request_timestamp: Annotated[str, Header()] = "") -> dict[str, int]:
    """Signed with HubSpot's v3 scheme. Only the live workspace receives these events."""
    s, body = get_settings(), await request.body()
    uri = s.public_api_url.rstrip("/") + request.url.path + (f"?{request.url.query}" if request.url.query else "")
    if not verify_hubspot_v3(s.hubspot_client_secret, "POST", uri, body, x_hubspot_request_timestamp, x_hubspot_signature_v3):
        raise Unauthorized("Invalid webhook signature", code="invalid_signature")
    workspace = db.scalar(select(Workspace).where(Workspace.slug == s.live_workspace_slug))
    if not workspace or not is_live(workspace):
        raise NotFound("No live workspace is configured")
    events = _json(body)
    events = events if isinstance(events, list) else [events]
    accepted = 0
    for event in events[:500]:
        if isinstance(event, dict) and "objectId" in event:
            external = f"{event.get('eventId')}:{event.get('subscriptionType')}:{event['objectId']}:{event.get('occurredAt')}"
            accepted += webhooks.receive(db, workspace.id, "hubspot", external, str(event.get("subscriptionType", "")), event)
    db.commit()
    return {"accepted": accepted, "duplicates": len(events) - accepted}


@router.post("/webhooks/leads", status_code=202, tags=["Webhooks"])
async def lead_webhook(request: Request, db: Db, x_workspace: Annotated[str, Header()] = "", x_timestamp: Annotated[str, Header()] = "",
                       x_signature: Annotated[str, Header()] = "", x_event_id: Annotated[str, Header(max_length=100)] = "") -> dict[str, str]:
    """Signature: hex HMAC-SHA256 of `{timestamp}.{body}` with the workspace webhook secret."""
    body = await request.body()
    if len(body) > 65_536:
        raise Invalid("The payload is larger than 64 KB")
    workspace = db.scalar(select(Workspace).where(Workspace.slug == x_workspace))
    if not workspace or not verify_payload(derive_webhook_secret(str(workspace.id)), x_timestamp, body, x_signature):
        raise Unauthorized("Invalid webhook signature", code="invalid_signature")
    if not x_event_id:
        raise Invalid("The X-Event-Id header is required so repeated deliveries can be ignored")
    payload = _json(body)
    if not isinstance(payload, dict):
        raise Invalid("The payload must be a JSON object")
    fresh = webhooks.receive(db, workspace.id, "leads", x_event_id, "lead.submitted", payload)
    db.commit()
    return {"status": "accepted" if fresh else "duplicate"}


def _json(body: bytes) -> Any:
    try:
        return json.loads(body.replace(b"\\u0000", b""))
    except ValueError as exc:
        raise Invalid("The payload is not valid JSON") from exc


# --- notifications ---
def _mine(ctx: Ctx) -> Any:
    return (Notification.workspace_id == ctx.ws) & or_(Notification.user_id.is_(None), Notification.user_id == ctx.user.id)


@router.get("/notifications", tags=["Notifications"])
def notifications(ctx: Context, page: Paging, unread: bool = False) -> dict[str, Any]:
    query = select(Notification).where(_mine(ctx))
    if unread:
        query = query.where(Notification.read_at.is_(None))
    result = page.paginate(ctx.db, query.order_by(Notification.created_at.desc()))
    result["items"] = [NotificationOut.model_validate(n) for n in result["items"]]
    result["unread"] = ctx.db.scalar(select(func.count()).select_from(Notification).where(_mine(ctx), Notification.read_at.is_(None)))
    return result


@router.post("/notifications/read", response_model=Message, tags=["Notifications"])
def mark_read(ctx: Context, notification_id: uuid.UUID | None = None):
    stmt = update(Notification).where(_mine(ctx), Notification.read_at.is_(None)).values(read_at=datetime.now(UTC))
    if notification_id:
        stmt = stmt.where(Notification.id == notification_id)
    ctx.db.execute(stmt)
    ctx.db.commit()
    return {"message": "Marked as read"}


# --- settings ---
@router.get("/settings", tags=["Workspace"])
def read_settings(ctx: Context) -> dict[str, Any]:
    s, live = get_settings(), is_live(ctx.workspace)
    return {"mode": "live" if live else "demo", "notifications": notification_settings(ctx.workspace), "notification_events": EVENTS,
            "integrations": {"gemini": {"configured": bool(s.gemini_api_key), "model": s.gemini_model, "live": live},
                             "hubspot": {"configured": bool(s.hubspot_access_token), "live": live},
                             "slack": {"configured": bool(s.slack_webhook_url), "live": live}}}


@router.put("/settings/notifications", response_model=Message, tags=["Workspace"])
def save_notifications(body: NotificationPrefs, ctx: Admin):
    ctx.workspace.settings = ctx.workspace.settings | {"notifications": body.model_dump()}
    audit(ctx.db, ctx.ws, ctx.user.id, "notifications.configured", "workspace", ctx.ws, slack_enabled=body.slack_enabled)
    ctx.db.commit()
    return {"message": "Notification settings saved"}


@router.post("/settings/notifications/test", response_model=Message, tags=["Workspace"])
def test_notification(ctx: Admin):
    created = notify(ctx.db, ctx.ws, "automation", "Test notification", body="Notifications are working.", link="/settings",
                     dedupe_key=f"test:{datetime.now(UTC):%Y%m%d%H%M%S}")
    ctx.db.commit()
    n = ctx.db.get(Notification, created) if created else None
    via = "Slack delivery is off." if not n or n.slack_status == "disabled" else "Slack delivery was queued." if is_live(ctx.workspace) \
        else "Slack delivery is simulated in demo mode."
    return {"message": f"Test notification created. {via}"}


@router.get("/settings/webhook", tags=["Workspace"])
def webhook_details(ctx: Admin) -> dict[str, str]:
    return {"url": f"{get_settings().public_api_url.rstrip('/')}/api/v1/webhooks/leads", "workspace": ctx.workspace.slug,
            "secret": derive_webhook_secret(str(ctx.ws))}


@router.get("/audit-logs", tags=["Workspace"])
def audit_logs(ctx: Admin, page: Paging) -> dict[str, Any]:
    result = page.paginate(ctx.db, select(AuditLog).where(AuditLog.workspace_id == ctx.ws).order_by(AuditLog.created_at.desc()))
    ids = {a.user_id for a in result["items"] if a.user_id}
    names: dict[Any, str] = {row[0]: row[1] for row in ctx.db.execute(select(User.id, User.full_name).where(User.id.in_(ids)))}
    result["items"] = [{"id": a.id, "created_at": a.created_at, "action": a.action, "entity_type": a.entity_type, "entity_id": a.entity_id,
                        "user": names.get(a.user_id, "System"), "meta": a.meta} for a in result["items"]]
    return result
