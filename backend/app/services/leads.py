"""Lead writes and the shared post-ingestion step (score, route, trigger automations)."""

import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import Conflict, Invalid
from app.database.session import enqueue
from app.models import Account, Lead
from app.pipelines.load import load_leads
from app.pipelines.transform import normalize_record, quality_score
from app.services.audit import log_activity
from app.services.events import emit
from app.services.routing import route_leads
from app.services.scoring import score_leads
from app.utils import normalize as n


def create_lead(db: Session, ws: uuid.UUID, data: dict[str, Any], *, source: str, user_id: uuid.UUID | None = None) -> Lead:
    record, reasons = normalize_record(data, source)
    if reasons:
        raise Invalid("; ".join(reasons), details=reasons)
    if db.scalar(select(Lead.id).where(Lead.workspace_id == ws, Lead.email == record["email"])):
        raise Conflict("A lead with this email already exists", code="duplicate_lead")
    result = load_leads(db, ws, [record | {"row_number": 1, "raw": {}}])
    if not result.inserted_ids:
        raise Conflict("A person with a very similar name already exists at this company", code="possible_duplicate")
    lead = db.get_one(Lead, result.inserted_ids[0])
    log_activity(db, ws, "lead_created", "Lead created", lead_id=lead.id, account_id=lead.account_id, user_id=user_id,
                 description=f"Source: {source.replace('_', ' ')}")
    process_new_leads(db, ws, [lead.id])
    return lead


def update_lead(db: Session, lead: Lead, data: dict[str, Any], user_id: uuid.UUID) -> Lead:
    cleaners = {"email": n.normalize_email, "phone": n.normalize_phone, "website": n.normalize_domain,
                "industry": n.normalize_industry, "location": n.normalize_country, "company_size": n.normalize_size}
    changed = []
    for key, value in data.items():
        if value not in (None, "") and key in cleaners:
            cleaned = cleaners[key](value)
            if cleaned is None:
                raise Invalid(f"{key.replace('_', ' ').capitalize()} is not valid")
            value = cleaned
        value = value or None
        if value is None and key in ("email", "first_name", "company_name"):
            raise Invalid(f"{key.replace('_', ' ').capitalize()} is required")
        if key == "last_name":
            value = value or ""
        if getattr(lead, key) != value:
            setattr(lead, key, value)
            changed.append(key)
    if not changed:
        return lead
    if "email" in changed and db.scalar(select(Lead.id).where(
            Lead.workspace_id == lead.workspace_id, Lead.email == lead.email, Lead.id != lead.id)):
        raise Conflict("A lead with this email already exists", code="duplicate_lead")
    lead.data_quality = quality_score({c: getattr(lead, c, None) for c in (
        "email", "company_name", "first_name", "last_name", "job_title", "phone", "website", "industry", "company_size", "location")})
    db.flush()
    log_activity(db, lead.workspace_id, "lead_updated", "Lead updated", lead_id=lead.id, account_id=lead.account_id,
                 user_id=user_id, description=", ".join(c.replace("_", " ") for c in changed))
    if set(changed) - {"notes", "status"}:
        score_leads(db, lead.workspace_id, [lead.id], "lead_updated")
    return lead


def process_new_leads(db: Session, ws: uuid.UUID, lead_ids: list[uuid.UUID], *, route: bool = True) -> None:
    """Score before routing and events, so rules can use the score."""
    leads = [lead for lead, _ in score_leads(db, ws, lead_ids, "created")]
    if route:
        route_leads(db, ws, leads, notify_reps=len(leads) <= 20)
    for lead in leads:
        emit(db, ws, "new_lead_created", lead=lead, key=f"created:{lead.id}")


def enrich_from_account(db: Session, lead: Lead) -> list[str]:
    """Fill gaps from the lead's own account and colleagues. Nothing is guessed."""
    account = db.get(Account, lead.account_id) if lead.account_id else None
    if account is None:
        return []
    filled = []
    for attr, value in (("industry", account.industry), ("company_size", account.company_size), ("website", account.domain),
                        ("location", account.country), ("annual_revenue_range", account.annual_revenue_range)):
        if not getattr(lead, attr) and value:
            setattr(lead, attr, value)
            filled.append(attr)
    if filled:
        lead.data_quality = min(100, (lead.data_quality or 0) + 5 * len(filled))
        log_activity(db, lead.workspace_id, "enrichment", "Lead enriched from account data", lead_id=lead.id,
                     account_id=lead.account_id, description=", ".join(f.replace("_", " ") for f in filled))
        db.flush()
    return filled


def queue_new_leads(db: Session, ws: uuid.UUID, lead_ids: list[uuid.UUID], *, batch: int = 500) -> None:
    for start in range(0, len(lead_ids), batch):
        enqueue(db, "process_new_leads", workspace_id=str(ws), lead_ids=[str(i) for i in lead_ids[start : start + batch]])
