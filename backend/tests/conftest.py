"""Tests run against real PostgreSQL. Each pytest-xdist worker gets its own database."""

import os
import uuid

import psycopg

_worker = os.environ.get("PYTEST_XDIST_WORKER", "main")
_admin = os.environ.get("TEST_DATABASE_URL", "postgresql://gtmflow:gtmflow@127.0.0.1:55432/gtmflow")
_name = f"gtmflow_test_{_worker}"
_url = _admin.rsplit("/", 1)[0] + f"/{_name}"
_redis = os.environ.get("TEST_REDIS_URL", "redis://127.0.0.1:56379")
_slot = 1 + (int(_worker.removeprefix("gw")) if _worker.startswith("gw") else 14) % 15
os.environ.update(DATABASE_URL=_url, REDIS_URL=f"{_redis}/{_slot}", TASK_MODE="eager", ENVIRONMENT="test", APP_MODE="demo", LOG_LEVEL="CRITICAL",
                  SECRET_KEY="test-secret-key-that-is-long-enough-123", GEMINI_API_KEY="", HUBSPOT_ACCESS_TOKEN="", SLACK_WEBHOOK_URL="",
                  LOGIN_RATE_LIMIT_PER_MINUTE="1000", LIVE_WORKSPACE_SLUG="")

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import text  # noqa: E402


@pytest.fixture(scope="session", autouse=True)
def database():
    with psycopg.connect(_admin, autocommit=True) as conn:
        conn.execute(f'DROP DATABASE IF EXISTS "{_name}" WITH (FORCE)')
        conn.execute(f'CREATE DATABASE "{_name}"')
    from app.agents.graph import close
    from app.cli import migrate
    from app.database.session import engine

    migrate()
    yield
    close()
    engine.dispose()
    with psycopg.connect(_admin, autocommit=True) as conn:
        conn.execute(f'DROP DATABASE IF EXISTS "{_name}" WITH (FORCE)')


@pytest.fixture(autouse=True)
def clean(database):
    """Every test starts from an empty application."""
    from app.database.session import engine
    from app.utils.cache import client

    client().flushdb()
    yield
    with engine.begin() as conn:
        conn.execute(text("TRUNCATE users, workspaces CASCADE"))


@pytest.fixture
def client():
    from app.main import app

    with TestClient(app, raise_server_exceptions=False) as c:
        # Closing the app closes the shared agent pool, so it is reopened lazily by the next test.
        yield c


class Api:
    """A signed-in user."""

    def __init__(self, client, token, me):
        self.client, self.token, self.me = client, token, me
        self.ws, self.user_id = uuid.UUID(me["workspace"]["id"]), me["user"]["id"]

    def __call__(self, method, path, **kw):
        headers = {"Authorization": f"Bearer {self.token}"} | kw.pop("headers", {})
        self.client.cookies.clear()
        return self.client.request(method, f"/api/v1{path}", headers=headers, **kw)

    def ok(self, method, path, **kw):
        response = self(method, path, **kw)
        assert response.status_code < 300, response.text
        return response.json() if response.content else None

    def lead(self, first="Ada", last="Okafor", company="Aster Cloud", **extra):
        domain = company.lower().replace(" ", "-") + ".example.com"
        body = {"first_name": first, "last_name": last, "company_name": company, "website": domain,
                "email": f"{first}.{last}@{domain}".lower()} | extra
        return self.ok("POST", "/leads", json=body)


HOT = {"job_title": "Chief Revenue Officer", "industry": "SaaS", "company_size": "201-500", "location": "United States",
       "phone": "+12025550100", "annual_revenue_range": "$10M-$50M"}


def register(client, email="owner@acme.example.com", workspace="Acme"):
    r = client.post("/api/v1/auth/register", json={"full_name": "Olivia Owner", "email": email, "password": "correct-horse-battery", "workspace_name": workspace})
    assert r.status_code == 201, r.text
    return Api(client, r.json()["token"], r.json())


@pytest.fixture
def api(client):
    return register(client)


@pytest.fixture
def other(client):
    return register(client, "eve@other.example.com", "Other")


@pytest.fixture
def member(api, client):
    """Factory: add a user with the given role and sign in."""

    def make(role, name="Rep One", **settings):
        email = f"{name.replace(' ', '.').lower()}@acme.example.com"
        created = api.ok("POST", "/members", json={"full_name": name, "email": email, "password": "correct-horse-battery", "role": role})
        if settings:
            api.ok("PATCH", f"/members/{created['id']}", json=settings)
        r = client.post("/api/v1/auth/login", json={"email": email, "password": "correct-horse-battery"}).json()
        return Api(client, r["token"], r)

    return make


@pytest.fixture
def db():
    from app.database.session import SessionLocal

    with SessionLocal() as session:
        yield session


@pytest.fixture
def live(api, monkeypatch, request):
    """Turn the test workspace into the one live workspace, with fake credentials."""
    from app.core.config import get_settings
    from app.core.errors import IntegrationError

    s = get_settings()
    for key, value in {"app_mode": "live", "live_workspace_slug": api.me["workspace"]["slug"], "gemini_api_key": "test-gemini-key", "hubspot_access_token": "test-token",
                       "hubspot_client_secret": "test-client-secret", "slack_webhook_url": "https://hooks.slack.com/services/T/B/x"}.items():
        monkeypatch.setattr(s, key, value)
    monkeypatch.setattr("app.utils.retry.backoff_delay", lambda *a, **k: 0.0)

    def offline():
        raise IntegrationError("Tests must not call Gemini", provider="gemini")

    if not request.node.get_closest_marker("real_provider"):
        monkeypatch.setattr("app.services.ai.GeminiProvider", offline)
    return api
