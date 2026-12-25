"""Automation engine: runs allowlisted actions one by one and can resume after a failure."""

import logging
import uuid
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core.constants import LEAD_STATUSES
from app.core.errors import AppError, Conflict
from app.database.session import enqueue, session_scope
from app.models import AutomationWorkflow, Lead, WorkflowExecution, Workspace
from app.services import ai
from app.services.audit import log_activity, record_error
from app.services.crm import push_lead
from app.services.notifications import notify
from app.services.routing import route_leads
from app.services.scoring import score_leads
from app.workflows.conditions import check, lead_facts, matches

log = logging.getLogger(__name__)
TRIGGERS = ("new_lead_created", "lead_score_updated", "high_priority_lead", "crm_record_changed", "buying_signal_received",
            "scheduled", "incoming_webhook", "pipeline_completed")
LEADLESS_ACTIONS = ("create_notification",)
Handler = Callable[[Session, WorkflowExecution, Lead, dict[str, Any], int], str]


def _research(db: Session, ex: WorkflowExecution, lead: Lead, p: dict[str, Any], depth: int) -> str:
    report = ai.research_company(db, db.get_one(Workspace, ex.workspace_id), ai.lead_research_inputs(lead), user_id=None, lead=lead)
    return f"Report created ({'simulated' if report.provider == 'demo' else report.model})"


def _score(db: Session, ex: WorkflowExecution, lead: Lead, p: dict[str, Any], depth: int) -> str:
    _, result = score_leads(db, ex.workspace_id, [lead.id], "automation", depth=depth + 1)[0]
    return f"Score is {result.score} ({result.classification})"


def _assign(db: Session, ex: WorkflowExecution, lead: Lead, p: dict[str, Any], depth: int) -> str:
    if lead.assigned_to_id:
        return "Already assigned"
    return "Lead assigned" if route_leads(db, ex.workspace_id, [lead]) else "No representative is available"


def _outreach(db: Session, ex: WorkflowExecution, lead: Lead, p: dict[str, Any], depth: int) -> str:
    params = {k: p.get(k) for k in ("tone", "draft_type")}
    return f"{len(ai.generate_outreach(db, db.get_one(Workspace, ex.workspace_id), lead, params, user_id=None))} draft(s) created for review"


def _crm(db: Session, ex: WorkflowExecution, lead: Lead, p: dict[str, Any], depth: int) -> str:
    result = push_lead(db, db.get_one(Workspace, ex.workspace_id), lead, approved=False)
    return f"CRM record {result['operation']} ({result['mode']})"


def _status(db: Session, ex: WorkflowExecution, lead: Lead, p: dict[str, Any], depth: int) -> str:
    if p.get("status") not in LEAD_STATUSES:
        raise AppError("The action has no valid lead status")
    lead.status = p["status"]
    log_activity(db, ex.workspace_id, "status_change", f"Status set to {p['status']}", lead_id=lead.id, account_id=lead.account_id,
                 description=f"Automation: {ex.name}")
    return f"Status is now {p['status']}"


def _task(db: Session, ex: WorkflowExecution, lead: Lead, p: dict[str, Any], depth: int) -> str:
    due = datetime.now(UTC) + timedelta(days=int(p.get("due_days") or 2))
    log_activity(db, ex.workspace_id, "task", p.get("title") or f"Follow up with {lead.full_name}", lead_id=lead.id,
                 account_id=lead.account_id, user_id=lead.assigned_to_id, due_at=due.isoformat(), done=False)
    return f"Task due {due:%Y-%m-%d}"


ACTIONS: dict[str, Handler] = {"run_research": _research, "calculate_score": _score, "assign_representative": _assign,
                               "generate_outreach": _outreach, "sync_crm": _crm, "update_status": _status, "create_task": _task}
ACTION_TYPES = (*ACTIONS, "create_notification")


def _notify(db: Session, ex: WorkflowExecution, lead: Lead | None, p: dict[str, Any]) -> str:
    fields = {"Company": lead.company_name, "Lead Score": f"{lead.score}/100", "Industry": lead.industry or "Unknown",
              "Assigned To": lead.assigned_to.full_name if lead.assigned_to else "Unassigned"} if lead else {}
    created = notify(db, ex.workspace_id, "high_priority_lead" if lead and (lead.score or 0) >= 80 else "automation",
                     p.get("title") or (f"{ex.name}: {lead.full_name}" if lead else ex.name), body=p.get("message") or "",
                     user_id=lead.assigned_to_id if lead else None, link=f"/leads/{lead.id}" if lead else "/automations",
                     fields=fields, dedupe_key=f"automation:{ex.id}")
    return "Notification created" if created else "Already notified"


def run_automation(execution_id: uuid.UUID) -> None:
    """Finished steps are skipped on retry, so no action runs twice."""
    with session_scope() as db:
        claimed = db.scalar(update(WorkflowExecution).where(WorkflowExecution.id == execution_id, WorkflowExecution.status == "queued").values(
            status="running", started_at=datetime.now(UTC), attempts=WorkflowExecution.attempts + 1, error=None).returning(WorkflowExecution.id))
        if not claimed:
            return
        ex = db.get_one(WorkflowExecution, execution_id)
        workflow = db.get(AutomationWorkflow, ex.workflow_id) if ex.workflow_id else None
        if not ex.steps and workflow:  # freeze the actions so later edits do not change this run
            ex.steps = [{"name": f"{i}:{a['type']}", "label": a["type"].replace("_", " ").capitalize(), "params": a.get("params", {}),
                         "type": a["type"], "status": "pending", "runs": 0} for i, a in enumerate(workflow.actions)]
        if workflow:
            workflow.last_run_at = datetime.now(UTC)
        count = len(ex.steps)
    for index in range(count):
        try:
            with session_scope() as db:
                ex = db.get_one(WorkflowExecution, execution_id)
                if ex.status == "cancelled":
                    return
                if ex.steps[index]["status"] == "completed":
                    continue
                started = datetime.now(UTC)
                detail = _perform(db, ex, ex.steps[index])
                _set_step(ex, index, "completed", detail, started)
        except Exception as exc:
            log.exception("automation step failed", extra={"execution_id": str(execution_id)})
            _fail(execution_id, index, exc.message if isinstance(exc, AppError) else f"{type(exc).__name__}: unexpected error")
            return
    _finish(execution_id, "completed")


def _perform(db: Session, ex: WorkflowExecution, step: dict[str, Any]) -> str:
    lead = db.get(Lead, ex.lead_id) if ex.lead_id else None
    if step["type"] == "create_notification":
        return _notify(db, ex, lead, step["params"])
    if lead is None:
        return "Skipped: this trigger has no lead"
    return ACTIONS[step["type"]](db, ex, lead, step["params"], int(ex.context.get("depth", 0)))


def _set_step(ex: WorkflowExecution, index: int, status: str, detail: str, started: datetime) -> None:
    now = datetime.now(UTC)
    steps = [dict(s) for s in ex.steps]
    steps[index] |= {"status": status, "detail": detail, "runs": steps[index]["runs"] + 1, "started_at": started.isoformat(),
                     "finished_at": now.isoformat(), "duration_ms": int((now - started).total_seconds() * 1000)}
    ex.steps = steps


def _fail(execution_id: uuid.UUID, index: int, message: str) -> None:
    with session_scope() as db:
        ex = db.get_one(WorkflowExecution, execution_id)
        _set_step(ex, index, "failed", message, datetime.now(UTC))
        record_error(db, f"automation:{ex.name}", message, ex.workspace_id)
        notify(db, ex.workspace_id, "workflow_failed", f"Automation failed: {ex.name}", body=message, severity="error",
               link="/automations", dedupe_key=f"exec:{ex.id}:{ex.attempts}")
    _finish(execution_id, "failed", message)


def _finish(execution_id: uuid.UUID, status: str, error: str | None = None) -> None:
    with session_scope() as db:
        ex = db.get_one(WorkflowExecution, execution_id)
        ex.status, ex.error, ex.finished_at = status, error, datetime.now(UTC)
        ex.duration_ms = sum(s.get("duration_ms") or 0 for s in ex.steps)


def retry(db: Session, ex: WorkflowExecution) -> None:
    if ex.status not in ("failed", "cancelled"):
        raise Conflict("Only failed or cancelled executions can be retried")
    ex.status, ex.error, ex.finished_at = "queued", None, None
    db.flush()
    enqueue(db, "run_agent" if ex.kind == "research_agent" else "run_automation", execution_id=str(ex.id))


def start_workflow(db: Session, workflow: AutomationWorkflow, lead: Lead | None, *, user_id: uuid.UUID | None,
                   idempotency_key: str | None = None, trigger: str = "manual") -> WorkflowExecution:
    if idempotency_key and (existing := db.scalar(select(WorkflowExecution).where(
            WorkflowExecution.workspace_id == workflow.workspace_id, WorkflowExecution.idempotency_key == idempotency_key))):
        return existing
    ex = WorkflowExecution(id=uuid.uuid4(), workspace_id=workflow.workspace_id, kind="automation", name=workflow.name,
                           workflow_id=workflow.id, lead_id=lead.id if lead else None, created_by_id=user_id, status="queued",
                           trigger=trigger, context={"depth": 1}, steps=[], result={}, idempotency_key=idempotency_key)
    db.add(ex)
    db.flush()
    enqueue(db, "run_automation", execution_id=str(ex.id))
    return ex


def dry_run(workflow: AutomationWorkflow, lead: Lead | None, data: dict[str, Any]) -> dict[str, Any]:
    """Test a workflow without side effects."""
    facts = lead_facts(lead, data)
    return {"would_run": matches(workflow.conditions, facts),
            "conditions": [{**c, "actual": facts.get(c["field"]), "passed": check(c, facts)} for c in workflow.conditions],
            "actions": [a["type"] for a in workflow.actions]}
