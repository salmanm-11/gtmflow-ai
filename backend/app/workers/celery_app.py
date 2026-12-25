"""Celery entry point: worker (`-A app.workers.celery_app worker`) and beat."""

from typing import Any

from celery import Celery, Task
from celery.signals import setup_logging, worker_process_init

from app.core.config import get_settings
from app.core.errors import IntegrationError
from app.core.logging import configure_logging, correlation_id_var
from app.utils.retry import backoff_delay

settings = get_settings()
celery = Celery("gtmflow", broker=settings.redis_url)
celery.conf.update(
    task_default_queue="gtmflow", task_ignore_result=True, task_acks_late=True, task_reject_on_worker_lost=True,
    worker_prefetch_multiplier=1, task_soft_time_limit=600, task_time_limit=660, broker_connection_retry_on_startup=True,
    broker_transport_options={"visibility_timeout": 3600, "socket_timeout": 5, "socket_connect_timeout": 3},
    timezone="UTC", beat_schedule={"tick": {"task": "gtmflow.run", "schedule": 60.0, "args": ["scheduler_tick", {}, "beat"],
                                            "options": {"expires": 55}}},
)


@setup_logging.connect
def _logging(**_: Any) -> None:
    configure_logging(settings.log_level)


@worker_process_init.connect
def _fresh_connections(**_: Any) -> None:
    """Connections must not be shared across forked worker processes."""
    from app.database.session import engine

    engine.dispose(close=False)


@celery.task(name="gtmflow.run", bind=True, max_retries=3)
def run_task(self: Task, name: str, kwargs: dict[str, Any], correlation_id: str = "-") -> None:
    from app.workers.dispatch import dead_letter, describe, execute

    token = correlation_id_var.set(correlation_id)
    try:
        execute(name, kwargs)
    except Exception as exc:
        retryable = isinstance(exc, IntegrationError) and exc.retryable
        if retryable and self.request.retries < (self.max_retries or 0):
            wait = (exc.retry_after or 0) + backoff_delay(self.request.retries, base=2.0, cap=120.0)  # type: ignore[attr-defined]
            raise self.retry(exc=exc, countdown=wait) from exc
        dead_letter(name, kwargs, describe(exc), self.request.retries + 1)
        raise
    finally:
        correlation_id_var.reset(token)
