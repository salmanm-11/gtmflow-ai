"""Dashboard, analytics and monitoring."""

import asyncio
import time
import uuid
from datetime import UTC, date, datetime, timedelta
from datetime import time as dtime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select, text

from app.api.deps import Context, Ctx, require
from app.core.config import get_settings
from app.core.errors import Invalid
from app.database.session import SessionLocal
from app.middleware.observability import latency_summary
from app.models import DeadLetter, ErrorLog, Integration, PipelineRun, ScheduledJob, WebhookEvent, WorkflowExecution
from app.repositories import analytics as sql
from app.schemas.common import Message
from app.schemas.ops import JobOut
from app.services.ai import is_live
from app.utils.cache import client as redis_client
from app.workers.tasks import replay

router = APIRouter()


def date_range(days: Annotated[int, Query(ge=1, le=366)] = 30, start: date | None = None, end: date | None = None) -> tuple[datetime, datetime]:
    """`days=1` is today. A custom start and end override it."""
    now = datetime.now(UTC)
    if start or end:
        if not start or not end or start > end or (end - start).days > 366:
            raise Invalid("Choose a start and end date at most 366 days apart")
        return datetime.combine(start, dtime(), UTC), min(now, datetime.combine(end, dtime(23, 59, 59), UTC))
    return datetime.combine((now - timedelta(days=days - 1)).date(), dtime(), UTC), now


Range = Annotated[tuple[datetime, datetime], Depends(date_range)]


@router.get("/dashboard", tags=["Dashboard"])
def dashboard(ctx: Context, period: Range) -> dict[str, Any]:
    data = sql.dashboard(ctx.db, ctx.ws, *period)
    integration = ctx.db.scalar(select(Integration).where(Integration.workspace_id == ctx.ws, Integration.provider == "hubspot"))
    data["crm"] = {"mode": "live" if is_live(ctx.workspace) else "demo", "status": integration.status if integration else "not_tested",
                   "last_sync_at": integration.last_sync_at if integration else None}
    return data | {"start": period[0], "end": period[1], "contains_synthetic_data": ctx.workspace.is_demo}


@router.get("/analytics", tags=["Analytics"])
def analytics(ctx: Context, period: Range) -> dict[str, Any]:
    return sql.analytics(ctx.db, ctx.ws, *period)


def check_database() -> dict[str, Any]:
    started = time.perf_counter()
    try:
        with SessionLocal() as db:
            db.execute(text("SELECT 1"))
        return {"status": "healthy", "latency_ms": round((time.perf_counter() - started) * 1000, 1)}
    except Exception as exc:
        return {"status": "down", "detail": type(exc).__name__}


def check_redis() -> dict[str, Any]:
    if not get_settings().redis_url:
        return {"status": "not_used", "detail": "The optional cache is off"}
    started = time.perf_counter()
    try:
        redis_client().ping()
        return {"status": "healthy", "latency_ms": round((time.perf_counter() - started) * 1000, 1)}
    except Exception as exc:
        optional = get_settings().task_mode != "celery"
        return {"status": "degraded" if optional else "down", "detail": "Not connected; caching is off" if optional else type(exc).__name__}


def check_worker() -> dict[str, Any]:
    if get_settings().task_mode != "celery":
        return {"status": "healthy", "detail": "Tasks finish inside each request" if get_settings().task_mode == "eager" else "Tasks run inside the API process"}
    from app.workers.celery_app import celery

    try:
        with celery.connection_for_write(connect_timeout=1) as conn:
            conn.ensure_connection(max_retries=1, timeout=1)
            replies = celery.control.inspect(timeout=1.0, connection=conn).ping() or {}
        return {"status": "healthy" if replies else "down", "detail": f"{len(replies)} worker(s) online"}
    except Exception as exc:
        return {"status": "down", "detail": type(exc).__name__}


def queue_size() -> int | None:
    try:
        return int(redis_client().llen("gtmflow")) if get_settings().task_mode == "celery" else 0
    except Exception:
        return None


async def run_checks() -> dict[str, dict[str, Any]]:
    """Checks run at the same time, so one slow service does not delay the others."""
    names = ("database", "redis", "worker")
    results = await asyncio.gather(*(asyncio.to_thread(f) for f in (check_database, check_redis, check_worker)))
    return dict(zip(names, results, strict=True))


def _provider(live: bool, configured: bool, errors: int) -> dict[str, Any]:
    if not live:
        return {"status": "simulated", "detail": "Demo mode"}
    if not configured:
        return {"status": "down", "detail": "Credentials are missing"}
    return {"status": "degraded" if errors else "healthy", "detail": f"{errors} error(s) in 24 hours"}


@router.get("/monitoring", tags=["Monitoring"])
async def monitoring(ctx: Context) -> dict[str, Any]:
    checks = await run_checks()
    return await asyncio.to_thread(_monitoring, ctx, checks)


def _monitoring(ctx: Ctx, checks: dict[str, dict[str, Any]]) -> dict[str, Any]:
    db, since, s, live = ctx.db, datetime.now(UTC) - timedelta(days=7), get_settings(), is_live(ctx.workspace)
    day = datetime.now(UTC) - timedelta(days=1)
    ex = WorkflowExecution
    done, failed, active, avg_ms = db.execute(select(
        func.count().filter(ex.status == "completed"), func.count().filter(ex.status == "failed"),
        func.count().filter(ex.status.in_(("queued", "running"))), func.avg(ex.duration_ms).filter(ex.status == "completed"),
    ).where(ex.workspace_id == ctx.ws, ex.created_at >= since)).one()
    runs, run_failures = db.execute(select(func.count(), func.count().filter(PipelineRun.status == "failed")).where(
        PipelineRun.workspace_id == ctx.ws, PipelineRun.created_at >= since)).one()
    hooks, hook_failures = db.execute(select(func.count(), func.count().filter(WebhookEvent.status == "failed")).where(
        WebhookEvent.workspace_id == ctx.ws, WebhookEvent.created_at >= since)).one()
    errors = db.scalars(select(ErrorLog).where(ErrorLog.workspace_id == ctx.ws).order_by(ErrorLog.created_at.desc()).limit(25)).all()
    recent = [e for e in errors if e.created_at >= day]
    letters = db.scalars(select(DeadLetter).where(DeadLetter.workspace_id == ctx.ws, DeadLetter.status == "open").order_by(DeadLetter.created_at.desc()).limit(25)).all()
    checks["gemini"] = _provider(live, bool(s.gemini_api_key), sum("gemini" in e.message.lower() for e in recent))
    checks["hubspot"] = _provider(live, bool(s.hubspot_access_token), sum("hubspot" in e.message.lower() for e in recent))
    latency = latency_summary()
    checks["api"] = {"status": "healthy", "detail": f"{latency['requests']} recent requests in this process"}
    return {"services": checks, "api": latency, "queue_size": queue_size(),
            "workflows": {"completed": done, "failed": failed, "active": active, "avg_duration_ms": round(float(avg_ms)) if avg_ms is not None else None,
                          "success_rate": round(100 * done / (done + failed), 1) if done + failed else None},
            "pipelines": {"runs": runs, "failed": run_failures}, "webhooks": {"received": hooks, "failed": hook_failures},
            "errors": [{"id": e.id, "source": e.source, "message": e.message, "request_id": e.request_id, "created_at": e.created_at} for e in errors],
            "dead_letters": [{"id": d.id, "task": d.task, "error": d.error, "attempts": d.attempts, "created_at": d.created_at} for d in letters],
            "jobs": [JobOut.model_validate(j) for j in db.scalars(select(ScheduledJob).order_by(ScheduledJob.name))]}


@router.post("/monitoring/dead-letters/{letter_id}/retry", status_code=202, response_model=Message, tags=["Monitoring"])
def retry_dead_letter(letter_id: uuid.UUID, ctx: Annotated[Ctx, Depends(require("monitoring:operate"))]):
    letter = ctx.get(DeadLetter, letter_id, "Failed task")
    if letter.status != "open":
        raise Invalid("This task was already retried")
    letter.status = "retried"
    replay(ctx.db, letter.task, letter.payload)
    ctx.db.commit()
    return {"message": "The task was queued again"}
