"""Start, resume, approve and cancel research agent executions."""

import logging
import uuid
from datetime import UTC, datetime
from typing import Any

from langgraph.types import Command
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.agents.graph import compiled
from app.agents.recorder import Cancelled
from app.core.errors import AppError, Conflict
from app.database.session import enqueue, session_scope
from app.models import Lead, WorkflowExecution
from app.services.audit import record_error
from app.services.notifications import notify

log = logging.getLogger(__name__)
ACTIVE = ("queued", "running", "waiting_approval")


def start(db: Session, lead: Lead, *, user_id: uuid.UUID | None, product: str | None = None, trigger: str = "manual") -> WorkflowExecution:
    active = db.scalar(select(WorkflowExecution).where(
        WorkflowExecution.workspace_id == lead.workspace_id, WorkflowExecution.lead_id == lead.id,
        WorkflowExecution.kind == "research_agent", WorkflowExecution.status.in_(ACTIVE)).limit(1))
    if active:
        raise Conflict("The research agent is already running for this lead", details={"execution_id": str(active.id)})
    execution = WorkflowExecution(id=uuid.uuid4(), workspace_id=lead.workspace_id, kind="research_agent",
                                  name=f"Research agent: {lead.full_name}, {lead.company_name}"[:200], lead_id=lead.id,
                                  created_by_id=user_id, trigger=trigger, context={"product": product}, status="queued")
    db.add(execution)
    db.flush()
    enqueue(db, "run_agent", execution_id=str(execution.id))
    return execution


def run_agent(execution_id: uuid.UUID, decision: dict[str, Any] | None = None) -> None:
    """Run from the start, or continue from the last checkpoint after a failure or an approval."""
    expected = "waiting_approval" if decision else "queued"
    with session_scope() as db:
        claimed = db.scalar(update(WorkflowExecution).where(
            WorkflowExecution.id == execution_id, WorkflowExecution.status == expected).values(
            status="running", error=None, started_at=datetime.now(UTC), attempts=WorkflowExecution.attempts + 1)
            .returning(WorkflowExecution.id))
        if not claimed:
            return
        ex = db.get_one(WorkflowExecution, execution_id)
        initial = {"execution_id": str(ex.id), "workspace_id": str(ex.workspace_id), "lead_id": str(ex.lead_id),
                   "user_id": str(ex.created_by_id) if ex.created_by_id else None, "product": ex.context.get("product")}
    graph, config = compiled(), {"configurable": {"thread_id": str(execution_id)}}
    try:
        payload: Any = Command(resume=decision) if decision else (None if graph.get_state(config).next else initial)
        graph.invoke(payload, config)
        state = graph.get_state(config)
        waiting = "human_approval" in state.next
        _finish(execution_id, "waiting_approval" if waiting else "completed", result=_result(state.values))
    except Cancelled:
        _finish(execution_id, "cancelled")
    except Exception as exc:
        log.exception("agent failed", extra={"execution_id": str(execution_id)})
        _finish(execution_id, "failed", error=exc.message if isinstance(exc, AppError) else f"{type(exc).__name__}: unexpected error")


def _result(values: dict[str, Any]) -> dict[str, Any]:
    keys = ("outcome", "research_id", "draft_ids", "score", "classification", "signals", "product_fit", "warnings", "possible_duplicates", "crm")
    return {k: values[k] for k in keys if k in values}


def _finish(execution_id: uuid.UUID, status: str, *, result: dict[str, Any] | None = None, error: str | None = None) -> None:
    with session_scope() as db:
        ex = db.get_one(WorkflowExecution, execution_id, with_for_update=True)
        if ex.status == "cancelled":
            return
        ex.status, ex.error = status, error
        ex.result = result if result is not None else ex.result
        ex.duration_ms = sum(s.get("duration_ms") or 0 for s in ex.steps)
        if status == "waiting_approval":
            notify(db, ex.workspace_id, "approval_needed", "Approval needed: " + ex.name.removeprefix("Research agent: "),
                   body="Review the outreach drafts before anything is written to the CRM.", link=f"/research?execution={ex.id}",
                   severity="warning", dedupe_key=f"approval:{ex.id}")
            return
        ex.finished_at = datetime.now(UTC)
        if status == "failed":
            record_error(db, "research_agent", error or "", ex.workspace_id)
            notify(db, ex.workspace_id, "workflow_failed", f"Failed: {ex.name}", body=error or "", severity="error",
                   link=f"/research?execution={ex.id}", dedupe_key=f"exec:{ex.id}:{ex.attempts}")


def cancel(ex: WorkflowExecution) -> None:
    if ex.status not in ACTIVE:
        raise Conflict("Only active executions can be cancelled")
    ex.status, ex.finished_at = "cancelled", datetime.now(UTC)


def decide(db: Session, ex: WorkflowExecution, *, approved: bool, note: str | None, by: str) -> None:
    if ex.status != "waiting_approval":
        raise Conflict("This execution is not waiting for approval")
    enqueue(db, "run_agent", execution_id=str(ex.id), decision={"approved": approved, "note": note or "", "by": by})
