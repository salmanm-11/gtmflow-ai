"""Persists step-by-step progress of an execution, outside the step's own transaction."""

import uuid
from datetime import UTC, datetime

from app.core.errors import AppError
from app.core.logging import redact
from app.database.session import session_scope
from app.models import WorkflowExecution


class Cancelled(AppError):
    code = "cancelled"


def record_step(execution_id: str, name: str, label: str, status: str, detail: str = "") -> None:
    now = datetime.now(UTC)
    with session_scope() as db:
        execution = db.get_one(WorkflowExecution, uuid.UUID(execution_id), with_for_update=True)
        if execution.status == "cancelled" and status == "running":
            raise Cancelled("The execution was cancelled")
        steps = [dict(s) for s in execution.steps]
        current = next((s for s in steps if s["name"] == name), None)
        if current is None:
            current = {"name": name, "label": label, "runs": 0}
            steps.append(current)
        if status == "running":
            current |= {"started_at": now.isoformat(), "finished_at": None, "duration_ms": None, "runs": current["runs"] + 1}
        else:
            started = datetime.fromisoformat(current["started_at"])
            current |= {"finished_at": now.isoformat(), "duration_ms": int((now - started).total_seconds() * 1000)}
        current |= {"status": status, "detail": redact(detail)[:600]}
        execution.steps = steps
