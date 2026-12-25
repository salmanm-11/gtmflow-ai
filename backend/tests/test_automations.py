from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from sqlalchemy import func, select

from app.models import AutomationWorkflow, DeadLetter, PipelineRun, WorkflowExecution
from app.workers import dispatch, tasks
from tests.conftest import HOT

FAST_TRACK = {"name": "Hot lead", "trigger": "new_lead_created", "conditions": [{"field": "score", "op": "gt", "value": 60}], "actions": [
    {"type": "run_research"}, {"type": "assign_representative"}, {"type": "create_notification", "params": {"title": "Hot!"}}, {"type": "generate_outreach", "params": {"tone": "friendly"}}]}


def executions(api, **kw):
    return api.ok("GET", "/executions", params=kw)["items"]


def test_new_lead_runs_matching_workflow_once(api):
    api.ok("POST", "/automations", json=FAST_TRACK)
    api.lead("Cold", "Lead", "Dull Org")
    assert executions(api) == []
    api.lead(**HOT)
    ex = executions(api)[0]
    assert ex["status"] == "completed" and [s["status"] for s in ex["steps"]] == ["completed"] * 4
    assert api.ok("GET", "/research")["total"] == 1 and {d["tone"] for d in api.ok("GET", "/outreach")["items"]} == {"friendly"}
    assert len([n for n in api.ok("GET", "/notifications")["items"] if n["title"] == "Hot!"]) == 1
    assert api.ok("GET", "/automations")[0]["last_run_at"]


def test_failure_then_retry_skips_finished_steps(api, monkeypatch):
    from app.workflows import engine

    workflow = api.ok("POST", "/automations", json={"name": "W", "trigger": "incoming_webhook", "actions": [
        {"type": "create_task", "params": {"title": "Call"}}, {"type": "sync_crm"}, {"type": "update_status", "params": {"status": "contacted"}}]})
    lead = api.lead()
    api.ok("POST", f"/automations/{workflow['id']}/run", json={"lead_id": lead["id"]})
    ex = executions(api)[0]
    assert ex["status"] == "failed" and "writes are disabled" in ex["error"] and [s["status"] for s in ex["steps"]] == ["completed", "failed", "pending"]
    monkeypatch.setitem(engine.ACTIONS, "sync_crm", lambda *a: "ok")
    api.ok("POST", f"/executions/{ex['id']}/retry")
    again = api.ok("GET", f"/executions/{ex['id']}")
    assert again["status"] == "completed" and again["steps"][0]["runs"] == 1 and again["attempts"] == 2
    assert api.ok("GET", "/activities?type=task")["total"] == 1
    assert api.ok("GET", f"/leads/{lead['id']}")["status"] == "contacted"


def test_dry_run_has_no_side_effects(api):
    workflow = api.ok("POST", "/automations", json=FAST_TRACK)
    lead = api.lead()
    result = api.ok("POST", f"/automations/{workflow['id']}/test", json={"lead_id": lead["id"]})
    assert result["would_run"] is False and result["conditions"][0]["actual"] == lead["score"] and len(result["actions"]) == 4
    assert executions(api) == []


@pytest.mark.parametrize("change", [
    {"trigger": "rm -rf"}, {"actions": []}, {"actions": [{"type": "run_python"}]}, {"actions": [{"type": "update_status"}]}, {"actions": [{"type": "create_task", "params": {"code": "x"}}]},
    {"conditions": [{"field": "score", "op": "exec", "value": 1}]}, {"trigger": "scheduled"}, {"trigger": "pipeline_completed"}])
def test_schema_is_an_allowlist(api, change):
    assert api("POST", "/automations", json=FAST_TRACK | change).status_code == 422


def test_edit_toggle_delete_and_idempotent_run(api):
    workflow = api.ok("POST", "/automations", json=FAST_TRACK | {"conditions": []})
    url, lead = f"/automations/{workflow['id']}", api.lead()
    api.ok("PATCH", url, json={"enabled": False})
    before = len(executions(api))
    api.lead("Ben", "Lin", "Blue")
    assert len(executions(api)) == before
    a, b = (api.ok("POST", url + "/run", json={"lead_id": lead["id"]}, headers={"Idempotency-Key": "k"})["id"] for _ in range(2))
    assert a == b
    assert api("POST", url + "/run", json={}).status_code == 422
    assert api.ok("PUT", url, json=FAST_TRACK | {"name": "Renamed"})["name"] == "Renamed"
    assert "run_research" in api.ok("GET", "/automations/schema")["actions"]
    api.ok("DELETE", url)
    assert executions(api)[0]["workflow_id"] is None


def test_chained_automations_stop(api, db):
    """Two workflows that trigger each other must not loop."""
    api.ok("POST", "/automations", json={"name": "A", "trigger": "lead_score_updated", "actions": [{"type": "calculate_score"}]})
    api.ok("POST", "/automations", json={"name": "B", "trigger": "high_priority_lead", "actions": [{"type": "calculate_score"}]})
    api.lead(**HOT)
    assert db.scalar(select(func.count()).select_from(WorkflowExecution)) < 5


def test_scheduled_workflow_and_jobs(api, db):
    created = api.ok("POST", "/automations", json={"name": "S", "trigger": "scheduled", "schedule_minutes": 60, "actions": [{"type": "create_notification"}]})
    row = db.get(AutomationWorkflow, UUID(created["id"]))
    row.next_run_at = datetime.now(UTC) - timedelta(seconds=1)
    db.commit()
    assert tasks.scheduler_tick()["workflows"] == 1 and tasks.scheduler_tick()["workflows"] == 0
    assert executions(api)[0]["status"] == "completed"
    for job in (tasks.recalculate_scores, tasks.daily_summary, tasks.daily_summary, tasks.cleanup):
        job()
    assert len([n for n in api.ok("GET", "/notifications")["items"] if n["event"] == "daily_summary"]) == 1


def test_stale_work_is_recovered(api, db):
    old = datetime.now(UTC) - timedelta(hours=1)
    lost = WorkflowExecution(id=uuid4(), workspace_id=api.ws, kind="automation", name="lost", status="running", started_at=old)
    waiting = WorkflowExecution(id=uuid4(), workspace_id=api.ws, kind="automation", name="waiting", status="queued", updated_at=old)
    run = PipelineRun(id=uuid4(), workspace_id=api.ws, pipeline_name="p", source_type="csv", status="running", started_at=old)
    db.add_all([lost, waiting, run])
    db.commit()
    tasks.recover_stale()
    db.expire_all()
    assert (lost.status, waiting.status, run.status) == ("failed", "completed", "failed")


def test_worker_failure_is_dead_lettered(api, db, monkeypatch):
    def crash(**_):
        raise RuntimeError("password=hunter2 boom")

    monkeypatch.setitem(tasks.TASKS, "score_leads", crash)
    dispatch.dispatch("score_leads", workspace_id=str(api.ws), lead_ids=[])
    letter = db.scalar(select(DeadLetter))
    assert letter.attempts == 1 and "hunter2" not in letter.error and letter.workspace_id == api.ws
    board = api.ok("GET", "/monitoring")
    assert board["dead_letters"][0]["task"] == "score_leads" and board["errors"]


def test_celery_dispatch_and_broker_outage(api, db, monkeypatch):
    from app.core.config import get_settings
    from app.workers import celery_app

    sent = []
    monkeypatch.setattr(get_settings(), "task_mode", "celery")
    monkeypatch.setattr(celery_app.run_task, "apply_async", lambda **kw: sent.append(kw["args"]))
    dispatch.dispatch("cleanup")
    assert sent[0][:2] == ["cleanup", {}]

    def down(**_):
        raise ConnectionError

    monkeypatch.setattr(celery_app.run_task, "apply_async", down)
    dispatch.dispatch("rescore_workspace", workspace_id=str(api.ws))
    assert "Broker unavailable" in db.scalar(select(DeadLetter.error))


def test_celery_task_body(api, db, monkeypatch):
    from celery.exceptions import Retry

    from app.core.errors import IntegrationError
    from app.workers.celery_app import run_task

    seen = []
    monkeypatch.setitem(tasks.TASKS, "cleanup", lambda: seen.append(1))
    run_task.run("cleanup", {})
    assert seen == [1]

    def limited():
        raise IntegrationError("slow down", retryable=True, retry_after=1)

    monkeypatch.setitem(tasks.TASKS, "cleanup", limited)
    monkeypatch.setattr(run_task, "retry", lambda **kw: Retry(when=kw["countdown"]))
    with pytest.raises(Retry):
        run_task.run("cleanup", {})
    monkeypatch.setattr(run_task, "max_retries", 0)
    with pytest.raises(IntegrationError):
        run_task.run("cleanup", {})
    assert db.scalar(select(DeadLetter.task)) == "cleanup"


def test_inline_mode_runs_in_threads(api, monkeypatch):
    from app.core.config import get_settings

    seen = []
    monkeypatch.setattr(get_settings(), "task_mode", "inline")
    monkeypatch.setitem(tasks.TASKS, "cleanup", lambda: seen.append(1))
    dispatch.dispatch("cleanup")
    dispatch._pool.shutdown(wait=True)
    dispatch._pool = None
    assert seen == [1]
    dispatch.shutdown()
