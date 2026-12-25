import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy.orm import Session

from app.core.logging import redact, request_id_var
from app.models import Activity, AuditLog, ErrorLog


def audit(db: Session, workspace_id: uuid.UUID, user_id: uuid.UUID | None, action: str,
          entity_type: str, entity_id: Any = None, **meta: Any) -> None:
    db.add(AuditLog(workspace_id=workspace_id, user_id=user_id, action=action, entity_type=entity_type,
                    entity_id=str(entity_id) if entity_id else None, meta=meta,
                    request_id=request_id_var.get()))


def log_activity(db: Session, workspace_id: uuid.UUID, type_: str, title: str, *,
                 lead_id: uuid.UUID | None = None, account_id: uuid.UUID | None = None,
                 opportunity_id: uuid.UUID | None = None, user_id: uuid.UUID | None = None,
                 description: str | None = None, **meta: Any) -> Activity:
    activity = Activity(workspace_id=workspace_id, type=type_, title=title[:300], lead_id=lead_id,
                        account_id=account_id, opportunity_id=opportunity_id, user_id=user_id,
                        description=description, meta=meta, occurred_at=datetime.now(UTC))
    db.add(activity)
    return activity


def record_error(db: Session, source: str, message: str, workspace_id: uuid.UUID | None = None) -> None:
    db.add(ErrorLog(source=source[:80], message=redact(message)[:4000], workspace_id=workspace_id,
                    request_id=request_id_var.get()))
