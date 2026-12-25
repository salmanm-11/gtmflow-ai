"""FastAPI application factory."""

import logging
import secrets
import threading
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import APIRouter, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest
from sqlalchemy.exc import IntegrityError, OperationalError
from starlette.exceptions import HTTPException

from app.api.routes import auth, automations, crm, insights, intelligence, leads, operations
from app.core.config import get_settings
from app.core.errors import AppError, IntegrationError, Unauthorized
from app.core.logging import request_id_var
from app.database.session import engine, session_scope
from app.middleware.observability import ObservabilityMiddleware
from app.services.audit import record_error

log = logging.getLogger("app")
settings = get_settings()


def _inline_scheduler(stop: threading.Event) -> None:
    """Replaces Celery Beat when everything runs in one service."""
    from app.workers.tasks import scheduler_tick

    while not stop.wait(60):
        try:
            scheduler_tick()
        except Exception:
            log.exception("scheduler tick failed")


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    stop = threading.Event()
    if settings.task_mode == "inline":
        threading.Thread(target=_inline_scheduler, args=(stop,), daemon=True, name="scheduler").start()
    log.info("started", extra={"mode": settings.app_mode, "tasks": settings.task_mode})
    yield
    from app.agents.graph import close
    from app.workers.dispatch import shutdown

    stop.set()
    shutdown()
    close()
    engine.dispose()
    log.info("stopped")


app = FastAPI(
    title="GTMFlow AI API", version="1.0.0", lifespan=lifespan, docs_url="/docs", redoc_url=None,
    description="Sales automation and data engineering platform. Sign in with `POST /api/v1/auth/login`, then send the "
                "returned token as `Authorization: Bearer <token>`.")
app.add_middleware(CORSMiddleware, allow_origins=settings.cors_origin_list, allow_credentials=True, allow_methods=["*"],
                   allow_headers=["Authorization", "Content-Type", "X-Requested-With", "Idempotency-Key", "X-Request-ID"], expose_headers=["X-Request-ID"])
app.add_middleware(ObservabilityMiddleware)


def error(status: int, code: str, message: str, details: Any = None, headers: dict[str, str] | None = None) -> JSONResponse:
    return JSONResponse({"error": {"code": code, "message": message, "details": details, "request_id": request_id_var.get()}}, status, headers=headers)


@app.exception_handler(AppError)
def handle_app_error(_: Request, exc: AppError) -> JSONResponse:
    if isinstance(exc, IntegrationError):
        log.warning("integration error", extra={"provider": exc.provider, "code": exc.code})
    headers = {"WWW-Authenticate": "Bearer"} if isinstance(exc, Unauthorized) else {"Retry-After": "60"} if exc.status_code == 429 else None
    return error(exc.status_code, exc.code, exc.message, exc.details, headers)


@app.exception_handler(RequestValidationError)
def handle_validation(_: Request, exc: RequestValidationError) -> JSONResponse:
    details = [{"field": ".".join(str(p) for p in e["loc"][1:]), "message": e["msg"].removeprefix("Value error, ")} for e in exc.errors()]
    return error(422, "validation_error", "; ".join(f"{d['field']}: {d['message']}".lstrip(": ") for d in details[:3]), details)


@app.exception_handler(HTTPException)
def handle_http(_: Request, exc: HTTPException) -> JSONResponse:
    return error(exc.status_code, "http_error", str(exc.detail))


@app.exception_handler(IntegrityError)
def handle_integrity(_: Request, exc: IntegrityError) -> JSONResponse:
    log.warning("integrity error", extra={"constraint": getattr(getattr(exc.orig, "diag", None), "constraint_name", None)})
    return error(409, "conflict", "This change conflicts with existing data")


@app.exception_handler(OperationalError)
def handle_database_down(_: Request, exc: OperationalError) -> JSONResponse:
    log.error("database error", exc_info=exc)
    return error(503, "database_unavailable", "The database is unavailable. Try again shortly.", headers={"Retry-After": "5"})


@app.exception_handler(Exception)
def handle_unexpected(request: Request, exc: Exception) -> JSONResponse:
    log.error("unhandled error", exc_info=exc)
    try:
        with session_scope() as db:
            record_error(db, f"api:{request.method} {request.url.path}", type(exc).__name__)
    except Exception:
        log.exception("error log could not be stored")
    return error(500, "internal_error", "Something went wrong. Use the request ID when you report this.")


@app.get("/health", tags=["Health"])
def health() -> dict[str, str]:
    """The process is up."""
    return {"status": "ok", "version": app.version}


@app.get("/health/ready", tags=["Health"])
def ready() -> JSONResponse:
    """The API can serve traffic. Redis is required only when Celery is used."""
    checks = {"database": insights.check_database(), "redis": insights.check_redis()}
    down = any(c["status"] == "down" for c in checks.values())
    return JSONResponse({"status": "unavailable" if down else "ready", "checks": checks}, 503 if down else 200)


@app.get("/metrics", tags=["Health"], include_in_schema=False)
def metrics(request: Request) -> Response:
    if settings.metrics_token and request.headers.get("authorization") != f"Bearer {settings.metrics_token}":
        raise Unauthorized("A metrics token is required")
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)


api = APIRouter(prefix="/api/v1")


@api.get("/cron", include_in_schema=False)
def cron(request: Request) -> dict[str, int]:
    """Runs due jobs on hosts without an always-on scheduler. Vercel sends CRON_SECRET as a bearer token."""
    expected = f"Bearer {settings.cron_secret}"
    if not settings.cron_secret or not secrets.compare_digest(request.headers.get("authorization", "").encode(), expected.encode()):
        raise Unauthorized("A cron secret is required")
    from app.workers.tasks import scheduler_tick

    return scheduler_tick(ahead_minutes=120)


for module in (auth, leads, crm, intelligence, automations, operations, insights):
    api.include_router(module.router)
app.include_router(api)

if settings.static_dir and Path(settings.static_dir).is_dir():
    root = Path(settings.static_dir).resolve()

    @app.get("/{path:path}", include_in_schema=False)
    def frontend(path: str) -> FileResponse:
        """Single-service deployments serve the built frontend from here."""
        if path.startswith("api/"):
            raise HTTPException(404, "Not found")
        target = (root / path).resolve()
        if path and target.is_file() and target.is_relative_to(root):
            cache = "public, max-age=31536000, immutable" if path.startswith("assets/") else "no-cache"
            return FileResponse(target, headers={"Cache-Control": cache})
        return FileResponse(root / "index.html", headers={"Cache-Control": "no-cache"})
