"""One entry point for background work: Celery, in-process threads, or synchronous (tests)."""

import logging
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from app.core.config import get_settings
from app.core.errors import AppError, IntegrationError
from app.core.logging import correlation_id_var
from app.utils.retry import with_retry

log = logging.getLogger(__name__)
MAX_ATTEMPTS = 4
_pool: ThreadPoolExecutor | None = None


def dispatch(name: str, **kwargs: Any) -> None:
    mode = get_settings().task_mode
    correlation_id = correlation_id_var.get()
    if mode == "celery":
        from app.workers.celery_app import run_task

        try:
            run_task.apply_async(args=[name, kwargs, correlation_id], retry=False)
        except Exception as exc:  # broker down: keep the work instead of losing it
            log.exception("broker unavailable")
            dead_letter(name, kwargs, f"Broker unavailable: {type(exc).__name__}", 0)
    elif mode == "inline":
        global _pool  # noqa: PLW0603
        _pool = _pool or ThreadPoolExecutor(max_workers=4, thread_name_prefix="task")
        _pool.submit(run_with_retry, name, kwargs, correlation_id)
    else:
        run_with_retry(name, kwargs, correlation_id)


def shutdown(wait: bool = True) -> None:
    global _pool  # noqa: PLW0603
    if _pool:
        _pool.shutdown(wait=wait, cancel_futures=True)
        _pool = None


def execute(name: str, kwargs: dict[str, Any]) -> None:
    from app.workers.tasks import TASKS

    TASKS[name](**kwargs)


def run_with_retry(name: str, kwargs: dict[str, Any], correlation_id: str = "-") -> None:
    token = correlation_id_var.set(correlation_id)
    try:
        with_retry(lambda: execute(name, kwargs), attempts=MAX_ATTEMPTS)
    except Exception as exc:
        log.exception("task failed", extra={"task": name})
        attempts = MAX_ATTEMPTS if isinstance(exc, IntegrationError) and exc.retryable else 1
        dead_letter(name, kwargs, describe(exc), attempts)
    finally:
        correlation_id_var.reset(token)


def describe(exc: Exception) -> str:
    return exc.message if isinstance(exc, AppError) else f"{type(exc).__name__}: {exc}"


def dead_letter(name: str, kwargs: dict[str, Any], error: str, attempts: int) -> None:
    """Park work that cannot succeed so an operator can inspect and replay it."""
    import uuid

    from app.core.logging import redact
    from app.database.session import SessionLocal
    from app.models import DeadLetter
    from app.services.audit import record_error
    from app.services.notifications import notify
    from app.workers.tasks import workspace_for

    with SessionLocal() as db:
        try:
            workspace_id = workspace_for(db, kwargs)
            letter = DeadLetter(id=uuid.uuid4(), task=name, payload=kwargs, error=redact(error)[:4000],
                                attempts=attempts, workspace_id=workspace_id)
            db.add(letter)
            record_error(db, f"task:{name}", error, workspace_id)
            if workspace_id and name != "send_slack":
                notify(db, workspace_id, "workflow_failed", f"Background task failed: {name.replace('_', ' ')}",
                       body=redact(error)[:500], severity="error", link="/monitoring",
                       dedupe_key=f"dlq:{letter.id}")
            db.commit()
        except Exception:
            log.exception("dead letter could not be stored", extra={"task": name})
