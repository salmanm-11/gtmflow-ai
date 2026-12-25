import json
import logging

import pytest
import redis
from redis.backoff import NoBackoff
from redis.retry import Retry
from sqlalchemy import select
from sqlalchemy.exc import OperationalError

from app.core.config import Settings
from app.core.logging import JsonFormatter, redact
from app.models import ErrorLog
from tests.conftest import HOT


def test_dashboard_numbers_match_the_data(api):
    hot = api.lead(**HOT)
    api.lead("Ben", "Lin", "Blue Labs")
    api.ok("PATCH", f"/leads/{hot['id']}", json={"status": "qualified"})
    api.ok("POST", "/opportunities", json={"name": "D", "account_id": hot["account_id"], "amount": 1000, "stage": "proposal"})
    data = api.ok("GET", "/dashboard?days=7")
    t = data["totals"]
    assert (t["total_leads"], t["qualified_leads"], t["total_accounts"]) == (2, 1, 2)
    assert data["pipeline"] == [{"currency": "USD", "value": 1000, "weighted": 600, "deals": 1}]
    assert [f["value"] for f in data["funnel"]] == [2, 1, 1, 0]
    assert sum(b["value"] for b in data["score_distribution"]) == 2 and len(data["lead_trend"]) == 7
    assert data["pipeline_trend"][-1]["value"] == 1000 and data["contains_synthetic_data"] is False
    assert data["top_accounts"][0]["name"] == "Aster Cloud" and data["recommendations"][0]["lead_id"] == hot["id"]
    assert api.ok("GET", "/dashboard?start=2020-01-01&end=2020-01-31")["totals"]["total_leads"] == 0
    assert api("GET", "/dashboard?start=2020-01-31&end=2020-01-01").status_code == 422
    assert len(api.ok("GET", "/dashboard?days=1")["lead_trend"]) == 1


def test_analytics(api):
    lead = api.lead(**HOT)
    opp = api.ok("POST", "/opportunities", json={"name": "D", "account_id": lead["account_id"], "amount": 10})
    api.ok("PATCH", f"/opportunities/{opp['id']}", json={"stage": "closed_won"})
    data = api.ok("GET", "/analytics")
    assert data["win_loss"]["win_rate"] == 100 and data["sources"][0]["leads"] == 1 and data["representatives"][0]["name"] == "Olivia Owner"


def test_empty_workspace(api):
    assert api.ok("GET", "/dashboard")["totals"]["conversion_rate"] == 0
    assert api.ok("GET", "/analytics")["win_loss"]["win_rate"] is None
    assert api.ok("GET", "/monitoring")["workflows"]["success_rate"] is None


def test_monitoring_and_health(api, client):
    board = api.ok("GET", "/monitoring")
    assert board["services"]["database"]["status"] == "healthy" and board["services"]["gemini"]["status"] == "simulated"
    assert board["api"]["requests"] > 0 and len(board["jobs"]) == 4
    assert client.get("/health").json()["status"] == "ok" and client.get("/health/ready").status_code == 200
    assert "http_requests_total" in client.get("/metrics").text


def test_metrics_token(client, monkeypatch):
    from app.core.config import get_settings

    monkeypatch.setattr(get_settings(), "metrics_token", "m")
    assert client.get("/metrics").status_code == 401
    assert client.get("/metrics", headers={"Authorization": "Bearer m"}).status_code == 200


def test_readiness_reports_a_database_outage(client, monkeypatch):
    def down():
        raise OperationalError("x", {}, Exception())

    monkeypatch.setattr("app.api.routes.insights.SessionLocal", down)
    response = client.get("/health/ready")
    assert response.status_code == 503 and response.json()["checks"]["database"]["status"] == "down"


def test_worker_check_in_celery_mode(monkeypatch):
    from app.api.routes import insights
    from app.core.config import get_settings

    monkeypatch.setattr(get_settings(), "task_mode", "celery")
    assert insights.check_worker()["status"] == "down"  # no worker is running in tests
    assert insights.queue_size() == 0


def test_redis_outage_degrades_but_does_not_break(api, monkeypatch):
    from app.utils import cache

    broken = redis.Redis(host="127.0.0.1", port=1, socket_connect_timeout=0.1, retry=Retry(NoBackoff(), 0))
    monkeypatch.setattr(cache, "client", lambda: broken)
    monkeypatch.setattr("app.api.routes.insights.redis_client", lambda: broken)
    assert api.ok("POST", "/research/generate", json={"company_name": "Acme"})["provider"] == "demo"
    assert cache.hit_rate_limit("x", 1) is False and cache.hit_rate_limit("x", 1) is True
    assert api.ok("GET", "/monitoring")["services"]["redis"]["status"] == "degraded"


def test_unexpected_errors_are_hidden_and_recorded(api, db, monkeypatch):
    def boom(*_):
        raise RuntimeError("secret internals")

    monkeypatch.setattr("app.api.routes.insights.sql.dashboard", boom)
    response = api("GET", "/dashboard")
    assert response.status_code == 500 and "secret internals" not in response.text
    assert db.scalar(select(ErrorLog.message)) == "RuntimeError"

    def lost(*_):
        raise OperationalError("x", {}, Exception())

    monkeypatch.setattr("app.api.routes.insights.sql.dashboard", lost)
    assert api("GET", "/dashboard").status_code == 503


def test_errors_share_one_shape(api, client):
    for response in (client.get("/nope"), api("GET", "/leads/not-a-uuid"), client.get("/api/v1/leads")):
        assert set(response.json()["error"]) == {"code", "message", "details", "request_id"}
    assert client.get("/health", headers={"X-Request-ID": "my-request-1"}).headers["x-request-id"] == "my-request-1"
    assert client.get("/health", headers={"X-Request-ID": "bad id\n"}).headers["x-request-id"] != "bad id"


def test_logs_are_json_and_redacted():
    record = logging.LogRecord("t", logging.INFO, "", 0, "login ada.okafor@x.example.com password=hunter2 Bearer abc.def", (), None)
    line = json.loads(JsonFormatter().format(record))
    assert line["message"] == "login a***@x.example.com password=[REDACTED] Bearer [REDACTED]"
    assert "hooks.slack.com" not in redact("https://hooks.slack.com/services/a/b")


def test_production_needs_a_real_secret():
    with pytest.raises(ValueError, match="SECRET_KEY"):
        Settings(environment="production", secret_key="short")
    assert Settings(database_url="postgres://u:p@h/d").database_url == "postgresql+psycopg://u:p@h/d"


def test_notifications(api):
    api.lead()
    page = api.ok("GET", "/notifications?unread=true")
    assert page["unread"] == page["total"] > 0
    api.ok("POST", f"/notifications/read?notification_id={page['items'][0]['id']}")
    api.ok("POST", "/notifications/read")
    assert api.ok("GET", "/notifications")["unread"] == 0


def test_profile_and_settings(api):
    assert api.ok("PATCH", "/auth/me", json={"job_title": "Boss", "timezone": "Asia/Kolkata"})["job_title"] == "Boss"
    settings = api.ok("GET", "/settings")
    assert settings["mode"] == "demo" and "key" not in json.dumps(settings["integrations"])


def test_seed_volumes_and_demo_login(client, db):
    from app.cli import reset_demo, seed
    from app.database.seed import DEMO_PASSWORD

    seed(), seed()
    r = client.post("/api/v1/auth/login", json={"email": "admin@northwind.example.com", "password": DEMO_PASSWORD}).json()
    from tests.conftest import Api

    demo = Api(client, r["token"], r)
    data = demo.ok("GET", "/dashboard?days=90")
    assert data["totals"]["total_leads"] == 1000 and data["totals"]["total_accounts"] == 250 and data["contains_synthetic_data"]
    assert demo.ok("GET", "/contacts")["total"] == 500 and demo.ok("GET", "/signals")["total"] == 100 and demo.ok("GET", "/research")["total"] == 100
    assert len(demo.ok("GET", "/opportunities")) == 50 and len(demo.ok("GET", "/automations")) == 10
    assert {m["role"] for m in demo.ok("GET", "/members")} == {"admin", "sales_manager", "account_executive", "bdr"}
    assert demo("POST", "/auth/password", json={"current_password": DEMO_PASSWORD, "new_password": "long-enough-pw"}).status_code == 403
    assert {x["classification"] for x in demo.ok("GET", "/leads?page_size=200")["items"]} >= {"Warm", "Nurture"}
    reset_demo()


def test_neon_pooled_url_uses_the_direct_host():
    from app.core.config import Settings

    url = Settings(database_url=" postgresql://u:p@ep-x-1-pooler.c-7.aws.neon.tech/db?sslmode=require\n").database_url
    assert url == "postgresql+psycopg://u:p@ep-x-1.c-7.aws.neon.tech/db?sslmode=require"


def test_vercel_needs_only_a_database_url(monkeypatch):
    from app.core.config import Settings

    for name in ("ENVIRONMENT", "TASK_MODE", "SECRET_KEY", "COOKIE_SECURE", "FRONTEND_URL", "PUBLIC_API_URL"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("VERCEL", "1")
    monkeypatch.setenv("VERCEL_PROJECT_PRODUCTION_URL", "demo.vercel.app")
    monkeypatch.setenv("DATABASE_URL", "postgresql://u:p@db.example.com/x")
    s = Settings()
    assert (s.environment, s.task_mode, s.cookie_secure, s.frontend_url) == ("production", "eager", True, "https://demo.vercel.app")
    assert len(s.secret_key) == 64 and s.secret_key == Settings().secret_key
    monkeypatch.setenv("SECRET_KEY", "k" * 40)
    assert Settings().secret_key == "k" * 40


def test_cron_requires_its_secret(client, monkeypatch):
    from app import main

    assert client.get("/api/v1/cron", headers={"Authorization": "Bearer "}).status_code == 401
    monkeypatch.setattr(main.settings, "cron_secret", "cron-test")
    assert client.get("/api/v1/cron", headers={"Authorization": "Bearer wrong"}).status_code == 401
    response = client.get("/api/v1/cron", headers={"Authorization": "Bearer cron-test"})
    assert response.status_code == 200 and set(response.json()) == {"jobs", "sources", "workflows"}


def test_project_dependencies_match_the_lock_file():
    import re
    import tomllib
    from pathlib import Path

    root = Path(__file__).parents[1]
    project = tomllib.loads((root / "pyproject.toml").read_text())["project"]["dependencies"]
    lock = set(re.findall(r"^([\w.-]+==[^\s;]+)", (root / "requirements.txt").read_text(), re.M))
    assert {re.sub(r"\[.*?\]", "", d) for d in project} <= lock
    assert len(project) == len((root / "requirements.in").read_text().split())


def test_app_works_without_a_redis_address(api, monkeypatch):
    from app.core.config import get_settings
    from app.utils import cache

    monkeypatch.setattr(get_settings(), "redis_url", "")
    cache.client.cache_clear()
    try:
        assert api.ok("POST", "/research/generate", json={"company_name": "Acme"})["provider"] == "demo"
        assert cache.hit_rate_limit("no-redis", 1) is False and cache.hit_rate_limit("no-redis", 1) is True
        assert api.ok("GET", "/monitoring")["services"]["redis"]["status"] == "not_used"
    finally:
        cache.client.cache_clear()
