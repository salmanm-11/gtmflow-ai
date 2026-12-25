"""Buying signals: ingestion with de-duplication, and the high-priority playbook."""

import hashlib
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.core.constants import HIGH_INTENT_SIGNALS
from app.core.errors import AppError
from app.database.session import enqueue
from app.models import Account, BuyingSignal, Lead, OutreachDraft, ResearchReport, Workspace
from app.services.ai import generate_outreach, lead_research_inputs, research_company
from app.services.audit import log_activity, record_error
from app.services.events import emit
from app.services.notifications import notify
from app.services.routing import route_leads
from app.services.scoring import score_leads

ACTIONS = {
    "demo_request": "Schedule a discovery call today", "form_submission": "Reply to the form submission today",
    "funding": "Congratulate the team and ask about growth plans", "expansion": "Ask how the expansion changes sales operations",
    "hiring": "Ask how new hires are ramped up", "leadership_change": "Introduce yourself to the new leader",
    "product_launch": "Ask about the go-to-market plan for the launch", "content_download": "Follow up on the downloaded content",
    "repeated_engagement": "Reach out while interest is high", "crm_change": "Review the CRM change and update the plan",
}


def add_signal(db: Session, workspace_id: uuid.UUID, account: Account, *, signal_type: str, description: str, source: str,
               occurred_at: datetime | None = None, confidence: str = "medium", priority: str | None = None,
               lead: Lead | None = None, external_id: str | None = None, depth: int = 0) -> tuple[BuyingSignal, bool]:
    """Return (signal, created). The same event on the same day is stored only once."""
    occurred_at = occurred_at or datetime.now(UTC)
    identity = external_id or f"{account.id}|{lead.id if lead else ''}|{signal_type}|{occurred_at:%Y-%m-%d}|{description.strip().lower()}"
    dedupe_key = hashlib.sha256(identity.encode()).hexdigest()
    priority = priority or ("high" if signal_type in HIGH_INTENT_SIGNALS and confidence != "low" else "medium")
    new_id = db.scalar(insert(BuyingSignal).values(
        id=uuid.uuid4(), workspace_id=workspace_id, account_id=account.id, lead_id=lead.id if lead else None,
        signal_type=signal_type, description=description, source=source, occurred_at=occurred_at, confidence=confidence,
        priority=priority, recommended_action=ACTIONS[signal_type], dedupe_key=dedupe_key, is_synthetic=False,
    ).on_conflict_do_nothing(index_elements=["workspace_id", "dedupe_key"]).returning(BuyingSignal.id))
    signal = db.scalars(select(BuyingSignal).where(
        BuyingSignal.workspace_id == workspace_id, BuyingSignal.dedupe_key == dedupe_key)).one()
    if not new_id:
        return signal, False
    log_activity(db, workspace_id, "buying_signal", f"Buying signal: {signal_type.replace('_', ' ')}",
                 lead_id=lead.id if lead else None, account_id=account.id, description=description)
    enqueue(db, "process_signal", signal_id=str(new_id))
    emit(db, workspace_id, "buying_signal_received", lead=lead, key=f"signal:{new_id}", depth=depth,
         data={"signal_type": signal_type, "signal_id": str(new_id)})
    return signal, True


def _prepare_outreach(db: Session, workspace: Workspace, lead: Lead) -> dict[str, Any]:
    """Reuse research and drafts from the last week, so repeated signals do not repeat AI work."""
    recent = datetime.now(UTC) - timedelta(days=7)
    report = db.scalar(select(ResearchReport).where(
        ResearchReport.workspace_id == workspace.id, ResearchReport.lead_id == lead.id, ResearchReport.created_at >= recent)
        .order_by(ResearchReport.created_at.desc()).limit(1))
    report = report or research_company(db, workspace, lead_research_inputs(lead), user_id=None, lead=lead)
    if not db.scalar(select(OutreachDraft.id).where(OutreachDraft.lead_id == lead.id, OutreachDraft.created_at >= recent).limit(1)):
        generate_outreach(db, workspace, lead, {}, user_id=None, research=report)
    return {"lead_id": str(lead.id), "report_id": str(report.id)}


def process_signal(db: Session, signal: BuyingSignal) -> dict[str, Any]:
    """Rescore the affected leads; high-priority signals also run the full playbook. Safe to repeat."""
    ws = signal.workspace_id
    query = select(Lead).where(Lead.workspace_id == ws, Lead.account_id == signal.account_id)
    if signal.lead_id:
        query = query.where(Lead.id == signal.lead_id)
    leads = list(db.scalars(query.limit(200)))
    if leads:
        score_leads(db, ws, [lead.id for lead in leads], f"signal:{signal.signal_type}")
    lead = signal.lead or max(leads, key=lambda x: x.score or 0, default=None)
    outcome: dict[str, Any] = {"rescored": len(leads)}
    if signal.priority != "high":
        return outcome
    workspace = db.get_one(Workspace, ws)
    if lead:
        route_leads(db, ws, [lead])
        try:
            with db.begin_nested():
                outcome |= _prepare_outreach(db, workspace, lead)
        except AppError as exc:  # an AI outage must not hide the alert itself
            record_error(db, "signal_playbook", exc.message, ws)
            outcome["ai_error"] = exc.message
    notify(db, ws, "buying_signal", f"High-priority signal: {signal.account.name}", severity="warning",
           body=signal.description, user_id=lead.assigned_to_id if lead else None,
           link=f"/leads/{lead.id}" if lead else f"/accounts/{signal.account_id}", dedupe_key=f"signal:{signal.id}",
           fields={"Company": signal.account.name, "Lead Score": f"{lead.score}/100" if lead else "No lead",
                   "Industry": signal.account.industry or "Unknown", "Buying Signal": signal.signal_type.replace("_", " ").capitalize(),
                   "Assigned To": lead.assigned_to.full_name if lead and lead.assigned_to else "Unassigned",
                   "Recommended Action": signal.recommended_action or ""})
    return outcome
