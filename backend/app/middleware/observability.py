"""Request ids, latency tracking, Prometheus metrics and security headers (pure ASGI)."""

import logging
import re
import time
import uuid
from collections import deque
from typing import Any

from prometheus_client import Counter, Histogram
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core.logging import correlation_id_var, request_id_var

log = logging.getLogger("app.request")
REQUESTS = Counter("http_requests_total", "HTTP requests", ["method", "route", "status"])
LATENCY = Histogram("http_request_duration_seconds", "HTTP latency", ["method", "route"])
_ID = re.compile(r"^[A-Za-z0-9_\-]{8,64}$")
# (finished_at, duration_ms, status) of recent requests handled by this process.
recent: deque[tuple[float, float, int]] = deque(maxlen=2000)


class ObservabilityMiddleware:
    def __init__(self, app: ASGIApp):
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        headers = {k.decode("latin-1"): v.decode("latin-1") for k, v in scope["headers"]}
        incoming = headers.get("x-request-id", "")
        request_id = incoming if _ID.match(incoming) else uuid.uuid4().hex
        correlation = headers.get("x-correlation-id", "")
        tokens = (request_id_var.set(request_id), correlation_id_var.set(correlation if _ID.match(correlation) else request_id))
        started, status = time.perf_counter(), 500

        async def send_wrapped(message: Message) -> None:
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
                message.setdefault("headers", []).extend([
                    (b"x-request-id", request_id.encode()), (b"x-content-type-options", b"nosniff"),
                    (b"x-frame-options", b"DENY"), (b"referrer-policy", b"strict-origin-when-cross-origin")])
            await send(message)

        try:
            await self.app(scope, receive, send_wrapped)
        finally:
            elapsed = time.perf_counter() - started
            route = getattr(scope.get("route"), "path", "unmatched")
            if scope["path"].startswith("/api/v1") and not route.startswith("/api"):
                route = f"/api/v1{route}" if route != "unmatched" else "/api/v1/unmatched"
            REQUESTS.labels(scope["method"], route, status).inc()
            LATENCY.labels(scope["method"], route).observe(elapsed)
            if route.startswith("/api"):
                recent.append((time.time(), elapsed * 1000, status))
            log.info("request", extra={"method": scope["method"], "route": route, "status": status, "duration_ms": round(elapsed * 1000, 1)})
            request_id_var.reset(tokens[0])
            correlation_id_var.reset(tokens[1])


def latency_summary() -> dict[str, Any]:
    values = sorted(d for _, d, _ in recent)
    if not values:
        return {"requests": 0, "avg_ms": None, "p95_ms": None, "error_rate": None}
    return {"requests": len(values), "avg_ms": round(sum(values) / len(values), 1),
            "p95_ms": round(values[min(len(values) - 1, int(len(values) * 0.95))], 1),
            "error_rate": round(100 * sum(s >= 500 for *_, s in recent) / len(values), 2)}
