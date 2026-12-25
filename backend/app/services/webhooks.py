"""Webhook inbox: store once, process in the background."""

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.core.constants import SIGNAL_TYPES
from app.core.errors import AppError, Conflict
from app.database.session import enqueue
from app.models import Account, Lead, WebhookEvent, Workspace
from app.services.audit import record_error
from app.services.events import emit
from app.services.leads import create_lead
from app.services.signals import add_signal
from app.utils.normalize import normalize_email

HUBSPOT_KINDS = {"contact": "contacts", "company": "companies", "deal": "deals",
                 "0-1": "contacts", "0-2": "companies", "0-3": "deals"}


def receive(db: Session, workspace_id: uuid.UUID, provider: str, external_id: str, event_type: str, payload: dict[str, Any]) -> bool:
    """Return False for an event that was already received."""
    event_id = db.scalar(insert(WebhookEvent).values(
        id=uuid.uuid4(), workspace_id=workspace_id, provider=provider, external_event_id=external_id[:160],
        event_type=event_type[:80], payload=payload, status="received",
    ).on_conflict_do_nothing(index_elements=["workspace_id", "provider", "external_event_id"]).returning(WebhookEvent.id))
    if event_id:
        enqueue(db, "process_webhook", event_id=str(event_id))
    return event_id is not None


def process_event(db: Session, event: WebhookEvent) -> None:
    if event.status == "processed":
        return
    try:
        with db.begin_nested():
            _hubspot(db, event) if event.provider == "hubspot" else _lead(db, event)
        event.status, event.error = "processed", None
    except AppError as exc:
        if getattr(exc, "retryable", False):
            raise
        event.status, event.error = "failed", exc.message
        record_error(db, f"webhook:{event.provider}", exc.message, event.workspace_id)
    event.processed_at = datetime.now(UTC)


def _lead(db: Session, event: WebhookEvent) -> None:
    ws, payload = event.workspace_id, event.payload
    email = normalize_email(payload.get("email"))
    lead: Lead | None
    try:
        lead = create_lead(db, ws, payload, source="webhook")
    except Conflict:
        lead = db.scalar(select(Lead).where(Lead.workspace_id == ws, Lead.email == email)) if email else None
        if lead is None:
            raise
    signal_type = payload.get("signal_type")
    if signal_type in SIGNAL_TYPES and lead.account_id:
        add_signal(db, ws, db.get_one(Account, lead.account_id), signal_type=signal_type, lead=lead,
                   description=str(payload.get("signal_description") or signal_type.replace("_", " ").capitalize())[:1000],
                   source="Lead webhook", confidence="high", external_id=f"webhook:{event.external_event_id}")
    emit(db, ws, "incoming_webhook", lead=lead, key=f"webhook:{event.id}", data={"signal_type": signal_type} if signal_type else {})


def _hubspot(db: Session, event: WebhookEvent) -> None:
    from app.services.crm import CrmSync

    kind = HUBSPOT_KINDS.get(str(event.payload.get("objectTypeId") or event.event_type.split(".")[0]))
    if not kind or event.event_type.endswith(".deletion"):
        return
    sync = CrmSync(db, db.get_one(Workspace, event.workspace_id))
    record = sync.adapter.get(kind, str(event.payload["objectId"]), sync.props(kind))
    if record:
        sync.pull(kind, record)
