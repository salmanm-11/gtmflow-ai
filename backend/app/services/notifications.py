"""In-app notifications with duplicate suppression, and optional Slack delivery."""

import uuid
from typing import Any

from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.database.session import enqueue
from app.models import Notification, Workspace

EVENTS = {
    "high_priority_lead": "High-priority leads", "buying_signal": "New buying signals",
    "lead_assigned": "Lead assignments", "research_completed": "Completed research",
    "pipeline_failed": "Failed pipelines", "crm_sync_error": "CRM synchronization errors",
    "workflow_failed": "Workflow failures", "daily_summary": "Daily sales summaries",
    "approval_needed": "Approval requests", "automation": "Automation messages",
}


def notification_settings(workspace: Workspace) -> dict[str, Any]:
    """Slack stays off until someone switches it on."""
    saved = (workspace.settings or {}).get("notifications", {})
    return {"slack_enabled": bool(saved.get("slack_enabled", False)),
            "slack_events": saved.get("slack_events", list(EVENTS))}


def notify(db: Session, workspace_id: uuid.UUID, event: str, title: str, *, dedupe_key: str,
           body: str = "", user_id: uuid.UUID | None = None, link: str | None = None,
           severity: str = "info", fields: dict[str, Any] | None = None) -> uuid.UUID | None:
    """Return the new notification id, or None when this alert was already raised."""
    prefs = notification_settings(db.get_one(Workspace, workspace_id))
    to_slack = prefs["slack_enabled"] and event in prefs["slack_events"]
    notification_id = db.scalar(insert(Notification).values(
        id=uuid.uuid4(), workspace_id=workspace_id, user_id=user_id, event=event, severity=severity,
        title=title[:300], body=body, link=link, fields=fields or {}, dedupe_key=dedupe_key[:200],
        slack_status="queued" if to_slack else "disabled",
    ).on_conflict_do_nothing(index_elements=["workspace_id", "dedupe_key"]).returning(Notification.id))
    if notification_id and to_slack:
        enqueue(db, "send_slack", notification_id=str(notification_id))
    return notification_id
