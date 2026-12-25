"""Domain events: match enabled workflows and queue one execution per event."""

import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.database.session import enqueue
from app.models import AutomationWorkflow, Lead, WorkflowExecution
from app.workflows.conditions import lead_facts, matches

MAX_DEPTH = 2  # an automation may trigger another one, but chains are cut here


def emit(db: Session, workspace_id: uuid.UUID, trigger: str, *, key: str, lead: Lead | None = None,
         data: dict[str, Any] | None = None, depth: int = 0) -> int:
    """Queue matching workflows. The unique key makes repeated events harmless."""
    if depth >= MAX_DEPTH:
        return 0
    cache = db.info.setdefault("workflows", {})
    if (workspace_id, trigger) not in cache:
        cache[workspace_id, trigger] = [(w.id, w.name, w.conditions) for w in db.scalars(
            select(AutomationWorkflow).where(
                AutomationWorkflow.workspace_id == workspace_id, AutomationWorkflow.trigger == trigger,
                AutomationWorkflow.enabled.is_(True)))]
    facts = lead_facts(lead, data)
    queued = 0
    for workflow_id, name, conditions in cache[workspace_id, trigger]:
        if not matches(conditions, facts):
            continue
        execution_id = db.scalar(insert(WorkflowExecution).values(
            id=uuid.uuid4(), workspace_id=workspace_id, kind="automation", name=name,
            workflow_id=workflow_id, lead_id=lead.id if lead else None, status="queued", trigger=trigger,
            context={"data": data or {}, "depth": depth}, steps=[], result={}, attempts=0,
            is_test=False, is_synthetic=False, idempotency_key=f"{workflow_id}:{key}"[:160],
        ).on_conflict_do_nothing(index_elements=["workspace_id", "idempotency_key"])
            .returning(WorkflowExecution.id))
        if execution_id:
            enqueue(db, "run_automation", execution_id=str(execution_id))
            queued += 1
    return queued
