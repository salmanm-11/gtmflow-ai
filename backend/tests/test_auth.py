from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select, update

from app.models import User, UserSession
from tests.conftest import register


def test_register_hashes_password_and_opens_session(client, db):
    api = register(client)
    user = db.scalar(select(User))
    assert user.password_hash.startswith("$argon2id$")
    assert api.ok("GET", "/auth/me")["role"] == "admin"
    assert db.scalar(select(UserSession.token_hash)) != api.token


def test_login_logout_and_expiry(api, client, db):
    bad = client.post("/api/v1/auth/login", json={"email": "owner@acme.example.com", "password": "wrong"})
    assert bad.status_code == 401 and bad.json()["error"]["code"] == "invalid_credentials"
    unknown = client.post("/api/v1/auth/login", json={"email": "nobody@acme.example.com", "password": "wrong"})
    assert unknown.json()["error"]["message"] == bad.json()["error"]["message"]
    api.ok("POST", "/auth/logout")
    assert api("GET", "/auth/me").status_code == 401
    again = client.post("/api/v1/auth/login", json={"email": "OWNER@acme.example.com", "password": "correct-horse-battery"}).json()
    api.token = again["token"]
    api.ok("GET", "/auth/me")
    db.execute(update(UserSession).values(expires_at=datetime.now(UTC) - timedelta(minutes=1)))
    db.commit()
    assert api("GET", "/auth/me").json()["error"]["code"] == "session_expired"


def test_cookie_requests_need_csrf_header(api, client):
    client.cookies.set("gtmflow_session", api.token)
    assert client.get("/api/v1/auth/me").status_code == 200
    body = {"full_name": "New Name"}
    assert client.patch("/api/v1/auth/me", json=body).json()["error"]["code"] == "csrf_failed"
    assert client.patch("/api/v1/auth/me", json=body, headers={"X-Requested-With": "gtmflow"}).json()["full_name"] == "New Name"


def test_registration_rules(api, client):
    body = {"full_name": "X", "email": "owner@acme.example.com", "password": "correct-horse-battery", "workspace_name": "W"}
    assert client.post("/api/v1/auth/register", json=body).status_code == 409
    assert client.post("/api/v1/auth/register", json=body | {"email": "a@b.example.com", "password": "short"}).status_code == 422


def test_login_rate_limit(client, monkeypatch):
    from app.core.config import get_settings

    monkeypatch.setattr(get_settings(), "login_rate_limit_per_minute", 2)
    codes = [client.post("/api/v1/auth/login", json={"email": "a@b.example.com", "password": "x"}).status_code for _ in range(4)]
    assert codes[0] == 401 and codes[-1] == 429


def test_password_change_signs_out_other_sessions(api, client):
    second = client.post("/api/v1/auth/login", json={"email": "owner@acme.example.com", "password": "correct-horse-battery"}).json()["token"]
    assert api("POST", "/auth/password", json={"current_password": "nope", "new_password": "another-long-one"}).status_code == 422
    api.ok("POST", "/auth/password", json={"current_password": "correct-horse-battery", "new_password": "another-long-one"})
    assert client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {second}"}).status_code == 401


@pytest.mark.parametrize("method,path,body", [
    ("PUT", "/settings/notifications", {"slack_enabled": True, "slack_events": []}),
    ("POST", "/automations", {"name": "x", "trigger": "new_lead_created", "actions": [{"type": "calculate_score"}]}),
    ("POST", "/members", {"full_name": "x", "email": "x@y.example.com", "password": "long-enough-pw", "role": "bdr"}),
    ("GET", "/settings/webhook", None), ("GET", "/audit-logs", None), ("POST", "/integrations/hubspot/test", None)])
def test_bdr_is_blocked_from_admin_actions(member, method, path, body):
    assert member("bdr")(method, path, json=body).status_code == 403


def test_bdr_cannot_delete_or_approve(api, member):
    lead, bdr = api.lead(), member("bdr")
    assert bdr("DELETE", f"/leads/{lead['id']}").status_code == 403
    assert bdr("POST", "/leads/bulk", json={"lead_ids": [lead["id"]], "action": "delete"}).status_code == 403
    draft = bdr.ok("POST", "/outreach/generate", json={"lead_id": lead["id"]})[0]
    assert bdr("PATCH", f"/outreach/{draft['id']}", json={"status": "approved"}).status_code == 403


def test_workspaces_are_isolated(api, other):
    lead = api.lead()
    for method, path in (("GET", f"/leads/{lead['id']}"), ("PATCH", f"/leads/{lead['id']}"), ("DELETE", f"/leads/{lead['id']}"), ("GET", f"/accounts/{lead['account_id']}"),
                         ("GET", f"/scoring/{lead['id']}"), ("GET", f"/leads/{lead['id']}/activities")):
        assert other(method, path, json={} if method == "PATCH" else None).status_code == 404, path
    assert other.ok("GET", "/leads")["total"] == 0
    assert other.ok("GET", "/search?q=ada") == []
    assert other("POST", "/outreach/generate", json={"lead_id": lead["id"]}).status_code == 404
    assert other("POST", "/leads/bulk", json={"lead_ids": [lead["id"]], "action": "delete"}).json()["message"].startswith("0 ")
    assert other("POST", f"/workspaces/{api.ws}/switch").status_code == 404
    assert "Ada" not in other("GET", "/leads/export").text


def test_member_management(api, member):
    rep = member("account_executive", capacity=10, territories=["India"])
    row = next(m for m in api.ok("GET", "/members") if m["role"] == "account_executive")
    assert row["capacity"] == 10
    me = next(m for m in api.ok("GET", "/members") if m["role"] == "admin")
    assert api("PATCH", f"/members/{me['id']}", json={"role": "bdr"}).status_code == 409
    assert api("DELETE", f"/members/{me['id']}").status_code == 409
    api.ok("DELETE", f"/members/{row['id']}")
    assert rep("GET", "/leads").status_code == 401
    assert api.ok("GET", "/audit-logs")["items"][0]["action"] == "member.removed"


def test_workspace_create_and_switch(api):
    ws = api.ok("POST", "/workspaces", json={"name": "Second"})
    me = api.ok("POST", f"/workspaces/{ws['id']}/switch")
    assert me["workspace"]["name"] == "Second" and len(me["workspaces"]) == 2
