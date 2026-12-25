"""Background task registry. Arguments are plain JSON so any runner can execute them."""

import uuid
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.agents.service import run_agent as _run_agent
from app.core.errors import AppError
from app.database.session import enqueue, session_scope
from app.integrations import slack
from app.models import (
    AutomationWorkflow,
    BuyingSignal,
    DataSource,
    ErrorLog,
    Lead,
    Notification,
    PipelineRun,
    ScheduledJob,
    UserSession,
    WebhookEvent,
    WorkflowExecution,
    Workspace,
)
from app.pipelines.runner import run_pipeline as _run_pipeline
from app.pipelines.runner import start_source
from app.services import leads as lead_service
from app.services.ai import is_live
from app.services.notifications import notify
from app.services.scoring import score_leads as _score_leads
from app.services.signals import process_signal as _process_signal
from app.services.webhooks import process_event
from app.workflows.engine import run_automation as _run_automation
from app.workflows.engine import start_workflow


def run_pipeline(run_id: str) -> None:
    with session_scope() as db:
        _run_pipeline(db, uuid.UUID(run_id))


def process_new_leads(workspace_id: str, lead_ids: list[str]) -> None:
    with session_scope() as db:
        lead_service.process_new_leads(db, uuid.UUID(workspace_id), [uuid.UUID(i) for i in lead_ids])


def score_leads(workspace_id: str, lead_ids: list[str], trigger: str = "manual") -> None:
    with session_scope() as db:
        _score_leads(db, uuid.UUID(workspace_id), [uuid.UUID(i) for i in lead_ids], trigger)


def rescore_workspace(workspace_id: str, trigger: str = "recalculation") -> None:
    ws = uuid.UUID(workspace_id)
    with session_scope() as db:
        ids = list(db.scalars(select(Lead.id).where(Lead.workspace_id == ws)))
    for start in range(0, len(ids), 500):
        with session_scope() as db:
            _score_leads(db, ws, ids[start : start + 500], trigger, emit_events=trigger != "weights_changed")


def process_signal(signal_id: str) -> None:
    with session_scope() as db:
        if signal := db.get(BuyingSignal, uuid.UUID(signal_id)):
            _process_signal(db, signal)


def run_automation(execution_id: str) -> None:
    _run_automation(uuid.UUID(execution_id))


def run_agent(execution_id: str, decision: dict[str, Any] | None = None) -> None:
    _run_agent(uuid.UUID(execution_id), decision)


def process_webhook(event_id: str) -> None:
    with session_scope() as db:
        if event := db.get(WebhookEvent, uuid.UUID(event_id)):
            process_event(db, event)


def send_slack(notification_id: str) -> None:
    with session_scope() as db:
        n = db.get(Notification, uuid.UUID(notification_id), with_for_update=True)
        if n is None or n.slack_status not in ("queued", "failed"):
            return
        if not is_live(db.get_one(Workspace, n.workspace_id)):
            n.slack_status = "simulated"
            return
        n.slack_status = "failed"
        db.commit()
        slack.send(n)
        n.slack_status = "sent"


# --- scheduled jobs ----------------------------------------------------------------------------

def recalculate_scores() -> None:
    """Signals age, so scores are refreshed daily."""
    with session_scope() as db:
        for ws in db.scalars(select(Workspace.id)):
            enqueue(db, "rescore_workspace", workspace_id=str(ws), trigger="daily_refresh")


def daily_summary() -> None:
    today = datetime.now(UTC)
    since = today - timedelta(days=1)
    with session_scope() as db:
        for ws in db.scalars(select(Workspace.id)).all():
            created, hot = db.execute(select(func.count(), func.count().filter(Lead.classification == "Hot")).where(
                Lead.workspace_id == ws, Lead.created_at >= since)).one()
            runs, failed = db.execute(select(func.count(), func.count().filter(WorkflowExecution.status == "failed")).where(
                WorkflowExecution.workspace_id == ws, WorkflowExecution.created_at >= since)).one()
            notify(db, ws, "daily_summary", f"Daily summary for {today:%d %b %Y}", link="/", dedupe_key=f"daily:{today:%Y%m%d}",
                   body=f"{created} new leads, {hot} hot. {runs} workflow runs, {failed} failed.")


def recover_stale() -> None:
    """Requeue lost work and fail runs whose worker disappeared, so they can be retried."""
    now = datetime.now(UTC)
    with session_scope() as db:
        for ex in db.scalars(select(WorkflowExecution).where(WorkflowExecution.status == "running",
                                                             WorkflowExecution.started_at < now - timedelta(minutes=20))):
            ex.status, ex.error, ex.finished_at = "failed", "The worker stopped before this run finished. Retry to resume.", now
        for run in db.scalars(select(PipelineRun).where(PipelineRun.status == "running", PipelineRun.started_at < now - timedelta(minutes=20))):
            run.status, run.error, run.finished_at = "failed", "The worker stopped before this run finished.", now
        late = now - timedelta(minutes=10)
        for ex in db.scalars(select(WorkflowExecution).where(WorkflowExecution.status == "queued", WorkflowExecution.updated_at < late).limit(200)):
            enqueue(db, "run_agent" if ex.kind == "research_agent" else "run_automation", execution_id=str(ex.id))
        for run in db.scalars(select(PipelineRun).where(PipelineRun.status == "queued", PipelineRun.updated_at < late).limit(50)):
            enqueue(db, "run_pipeline", run_id=str(run.id))


def cleanup() -> None:
    now = datetime.now(UTC)
    with session_scope() as db:
        db.execute(delete(UserSession).where(UserSession.expires_at < now))
        db.execute(delete(ErrorLog).where(ErrorLog.created_at < now - timedelta(days=30)))


def scheduler_tick(ahead_minutes: int = 0) -> dict[str, int]:
    """Runs every minute. Row locks with SKIP LOCKED make several schedulers safe.

    A once-a-day caller passes `ahead_minutes`, so work due shortly after the call does not wait another day.
    """
    now = datetime.now(UTC)
    due = now + timedelta(minutes=ahead_minutes)
    ran = {"jobs": 0, "sources": 0, "workflows": 0}
    with session_scope() as db:
        for job in db.scalars(select(ScheduledJob).where(ScheduledJob.enabled.is_(True), ScheduledJob.next_run_at <= due)
                              .with_for_update(skip_locked=True)):
            job.last_run_at, job.run_count = now, job.run_count + 1
            job.next_run_at = now + timedelta(seconds=job.interval_seconds)
            enqueue(db, job.task)
            ran["jobs"] += 1
        for source in db.scalars(select(DataSource).where(DataSource.enabled.is_(True), DataSource.schedule_minutes.is_not(None),
                                                          DataSource.next_run_at <= due).with_for_update(skip_locked=True)):
            start_source(db, source, trigger="schedule")
            ran["sources"] += 1
        for wf in db.scalars(select(AutomationWorkflow).where(
                AutomationWorkflow.enabled.is_(True), AutomationWorkflow.trigger == "scheduled",
                AutomationWorkflow.schedule_minutes.is_not(None), AutomationWorkflow.next_run_at <= due).with_for_update(skip_locked=True)):
            start_workflow(db, wf, None, user_id=None, trigger="scheduled", idempotency_key=f"sched:{wf.id}:{now:%Y%m%d%H%M}")
            wf.next_run_at = now + timedelta(minutes=wf.schedule_minutes or 60)
            ran["workflows"] += 1
    return ran


TASKS: dict[str, Callable[..., Any]] = {f.__name__: f for f in (
    run_pipeline, process_new_leads, score_leads, rescore_workspace, process_signal, run_automation, run_agent, process_webhook,
    send_slack, recalculate_scores, daily_summary, recover_stale, cleanup, scheduler_tick)}
DEFAULT_JOBS = (("Daily score refresh", "recalculate_scores", 86400), ("Daily sales summary", "daily_summary", 86400),
                ("Recover stale work", "recover_stale", 300), ("Clean up old data", "cleanup", 86400))


def ensure_jobs(db: Session) -> None:
    known = set(db.scalars(select(ScheduledJob.name)))
    now = datetime.now(UTC)
    for name, task, seconds in DEFAULT_JOBS:
        if name not in known:
            db.add(ScheduledJob(name=name, task=task, interval_seconds=seconds, next_run_at=now + timedelta(seconds=min(seconds, 3600))))


def workspace_for(db: Session, kwargs: dict[str, Any]) -> uuid.UUID | None:
    """Find the tenant a task belongs to, for error reporting."""
    if "workspace_id" in kwargs:
        return uuid.UUID(kwargs["workspace_id"])
    for key, model in (("run_id", PipelineRun), ("execution_id", WorkflowExecution), ("signal_id", BuyingSignal),
                       ("event_id", WebhookEvent), ("notification_id", Notification)):
        if key in kwargs:
            row: Any = db.get(model, uuid.UUID(kwargs[key]))
            return row.workspace_id if row else None
    return None


def replay(db: Session, task: str, payload: dict[str, Any]) -> None:
    if task not in TASKS:
        raise AppError("Unknown task")
    enqueue(db, task, **payload)
