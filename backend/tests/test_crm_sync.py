import json
import re
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from sqlalchemy import func, select

from app.core.errors import IntegrationError
from app.database.session import advisory_lock
from app.integrations.crm import HubSpotAdapter
from app.models import Account, Contact, CrmSyncLog, Integration, Lead, MockCrmRecord, Workspace
from app.services.crm import CrmSync
from tests.conftest import HOT


class HubSpot:
    """A small in-memory HubSpot that speaks the documented object and search endpoints."""

    def __init__(self):
        self.data = {"contacts": {}, "companies": {}, "deals": {}}
        self.calls, self.fail, self.reject = [], [], None
        self.transport = httpx.MockTransport(self.handle)

    def add(self, kind, props, when=None):
        rid = str(1000 + sum(len(v) for v in self.data.values()))
        self.data[kind][rid] = {"id": rid, "properties": dict(props), "updatedAt": (when or datetime.now(UTC)).isoformat()}
        return rid

    def handle(self, request):
        self.calls.append((request.method, request.url.path))
        assert request.headers["authorization"] == "Bearer test-token"
        if self.fail:
            return self.fail.pop(0)
        kind, rest = re.match(r"/crm/objects/2026-09/(\w+)/?(.*)", request.url.path).groups()
        body, store = json.loads(request.content or b"{}"), self.data[kind]
        if rest == "search":
            rows = sorted(store.values(), key=lambda r: r["updatedAt"])
            for f in body.get("filterGroups", [{}])[0].get("filters", []):
                if f["operator"] == "EQ":
                    rows = [r for r in rows if r["properties"].get(f["propertyName"]) == f["value"]]
                else:
                    floor = datetime.fromtimestamp(int(f["value"]) / 1000, UTC)
                    rows = [r for r in rows if datetime.fromisoformat(r["updatedAt"]) >= floor]
            start = int(body.get("after", 0))
            page = {"results": rows[start : start + 2]}  # tiny pages exercise pagination
            if len(rows) > start + 2:
                page["paging"] = {"next": {"after": str(start + 2)}}
            return httpx.Response(200, json=page)
        if request.method == "GET":
            return httpx.Response(200, json=store[rest] if rest else {"results": []}) if not rest or rest in store else httpx.Response(404)
        if self.reject and self.reject in json.dumps(body):
            return httpx.Response(400, json={"message": "Property values were not valid"})
        if request.method == "POST":
            return httpx.Response(201, json=store[self.add(kind, body["properties"])])
        if rest not in store:
            return httpx.Response(404)
        store[rest]["properties"] |= body["properties"]
        store[rest]["updatedAt"] = datetime.now(UTC).isoformat()
        return httpx.Response(200, json=store[rest])


@pytest.fixture
def hubspot(live, monkeypatch):
    server = HubSpot()
    monkeypatch.setattr("app.services.crm.HubSpotAdapter", lambda: HubSpotAdapter(server.transport))
    return server


def configure(api, **kw):
    current = api.ok("GET", "/integrations/hubspot")["config"]
    body = {k: current[k] for k in ("direction", "conflict_strategy", "write_enabled", "mappings")} | kw
    api.ok("PUT", "/integrations/hubspot", json=body)


def sync(api):
    run = api.ok("GET", f"/pipelines/{api.ok('POST', '/integrations/hubspot/sync')['id']}")
    return run


def test_pull_creates_updates_and_pages(live, hubspot, db):
    lead = live.lead()
    hubspot.add("companies", {"name": "Fjord Labs", "domain": "fjord.example.com"})
    for i in range(5):
        hubspot.add("contacts", {"email": f"p{i}@fjord.example.com", "firstname": f"P{i}"})
    hubspot.add("contacts", {"email": lead["email"], "firstname": "Ada", "jobtitle": "CEO"})
    assert sync(live)["status"] == "success"
    assert db.scalar(select(func.count()).select_from(Contact)) == 6
    assert db.scalar(select(Contact.account_id).where(Contact.email == "p1@fjord.example.com")) == db.scalar(select(Account.id).where(Account.name == "Fjord Labs"))
    assert db.scalar(select(Lead.job_title)) == "CEO"
    assert not any(m == "PATCH" or not p.endswith("search") for m, p in hubspot.calls)  # writes are off by default
    assert sync(live)["inserted"] == 0


def test_push_needs_permission_and_avoids_duplicates(live, hubspot):
    lead = live.lead(**HOT)
    existing = hubspot.add("contacts", {"email": lead["email"]}, datetime.now(UTC) - timedelta(days=1))
    configure(live, write_enabled=True, direction="push")
    sync(live)
    assert list(hubspot.data["contacts"]) == [existing] and hubspot.data["contacts"][existing]["properties"]["jobtitle"] == HOT["job_title"]
    assert len(hubspot.data["companies"]) == 1
    before = len(hubspot.calls)
    sync(live)
    assert not [c for c in hubspot.calls[before:] if c[0] == "PATCH"]  # nothing changed, nothing written


def test_rate_limit_is_retried_and_auth_failure_stops(live, hubspot, db):
    hubspot.fail = [httpx.Response(429, headers={"Retry-After": "0"}), httpx.Response(503)]
    assert sync(live)["status"] == "success"
    hubspot.fail = [httpx.Response(401)]
    run = sync(live)
    assert run["status"] == "failed" and "rejected the access token" in run["error"]
    page = live.ok("GET", "/integrations/hubspot")
    assert page["status"] == "error" and page["mode"] == "live"
    assert any(n["event"] == "crm_sync_error" for n in live.ok("GET", "/notifications")["items"])


def test_persistent_429_gives_up(live):
    server = HubSpot()
    server.fail = [httpx.Response(429)] * 10
    with pytest.raises(IntegrationError) as caught:
        HubSpotAdapter(server.transport).test()
    assert caught.value.code == "crm_rate_limited" and len(server.calls) == 4


def test_network_errors_are_retryable(live):
    def down(_):
        raise httpx.ConnectError("no route")

    with pytest.raises(IntegrationError, match="unreachable"):
        HubSpotAdapter(httpx.MockTransport(down)).test()


def test_partial_failure_is_logged_and_retried(live, hubspot):
    live.lead("Ada", "Okafor", "Aster Cloud")
    live.lead("Ben", "Lin", "Blue Labs")
    configure(live, write_enabled=True, direction="push")
    hubspot.reject = "ada.okafor"
    run = sync(live)
    assert run["status"] == "partial" and run["failed"] == 1 and len(hubspot.data["contacts"]) == 1
    logs = live.ok("GET", "/integrations/hubspot/logs?operation=failed")
    assert logs["total"] == 1 and "not valid" in logs["items"][0]["error"]
    hubspot.reject = None
    assert live.ok("POST", "/integrations/hubspot/retry-failed")["details"] == {"retried": 1, "resolved": 1}
    assert live.ok("GET", "/integrations/hubspot")["open_failures"] == 0


@pytest.mark.parametrize("strategy,winner", [("crm_wins", "Remote"), ("local_wins", "Local"), ("most_recent", "Remote")])
def test_conflict_strategies(live, hubspot, db, strategy, winner):
    lead = live.lead()
    rid = hubspot.add("contacts", {"email": lead["email"], "firstname": "Ada", "jobtitle": "Start"})
    sync(live)
    live.ok("PATCH", f"/leads/{lead['id']}", json={"job_title": "Local"})
    hubspot.data["contacts"][rid]["properties"]["jobtitle"] = "Remote"
    hubspot.data["contacts"][rid]["updatedAt"] = (datetime.now(UTC) + timedelta(seconds=30)).isoformat()
    configure(live, conflict_strategy=strategy, direction="pull")
    sync(live)
    assert live.ok("GET", f"/leads/{lead['id']}")["job_title"] == winner
    assert db.scalar(select(func.count()).select_from(CrmSyncLog).where(CrmSyncLog.operation == "conflict", CrmSyncLog.object_type == "leads")) == 1


def test_deal_stage_mapping(live, hubspot):
    lead = live.lead()
    opp = live.ok("POST", "/opportunities", json={"name": "Big deal", "account_id": lead["account_id"], "stage": "negotiation", "amount": 100})
    configure(live, write_enabled=True)
    sync(live)
    deal = next(iter(hubspot.data["deals"].values()))
    assert deal["properties"]["dealstage"] == "contractsent"
    deal["properties"] |= {"dealstage": "closedwon", "amount": "250.5"}
    deal["updatedAt"] = (datetime.now(UTC) + timedelta(seconds=5)).isoformat()
    sync(live)
    row = live.ok("GET", "/opportunities")[0]
    assert (row["id"], row["stage"], row["amount"], row["probability"]) == (opp["id"], "closed_won", 250.5, 100)


def test_config_validation_and_connection_test(live, hubspot):
    config = live.ok("GET", "/integrations/hubspot")["config"]
    base = {k: config[k] for k in ("direction", "conflict_strategy", "write_enabled")}
    for bad in ({"contacts": {"email": "email", "password": "x"}}, {"contacts": {"first_name": "firstname"}}, {"contacts": {"email": "Not Valid"}}):
        assert live("PUT", "/integrations/hubspot", json=base | {"mappings": bad}).status_code == 422
    assert live.ok("POST", "/integrations/hubspot/test")["ok"] is True
    hubspot.fail = [httpx.Response(403)]
    assert live.ok("POST", "/integrations/hubspot/test")["ok"] is False


def test_missing_credentials_are_explained(live, monkeypatch):
    from app.core.config import get_settings

    monkeypatch.setattr(get_settings(), "hubspot_access_token", "")
    result = live.ok("POST", "/integrations/hubspot/test")
    assert result == {"ok": False, "message": "HUBSPOT_ACCESS_TOKEN is not set", "mode": "live"}
    assert live.ok("GET", "/integrations/hubspot")["configured"] is False


def test_demo_adapter_round_trip(api, db):
    lead = api.lead(**HOT)
    assert "demo CRM" in api.ok("POST", f"/leads/{lead['id']}/crm-sync")["message"]
    record = db.scalar(select(MockCrmRecord))
    assert record.properties["email"] == lead["email"]
    record.properties = record.properties | {"jobtitle": "Chairwoman"}
    record.modified_at = datetime.now(UTC) + timedelta(seconds=5)
    db.commit()
    sync(api)
    assert api.ok("GET", f"/leads/{lead['id']}")["job_title"] == "Chairwoman"
    history = api.ok("GET", f"/leads/{lead['id']}/crm-history")
    assert {h["mode"] for h in history} == {"demo"} and len(history) == 2
    assert api.ok("GET", "/integrations/hubspot")["mode"] == "demo"


def test_only_one_sync_runs_at_a_time(api, db):
    workspace = db.get(Workspace, api.ws)
    with advisory_lock(f"crm:{api.ws}") as got:
        assert got
        run = sync(api)
    assert run["status"] == "failed" and "already running" in run["error"]
    assert CrmSync(db, workspace).run()["mode"] == "demo"


def test_cursor_is_kept_when_a_pull_fails(live, hubspot, db):
    hubspot.add("companies", {"name": "A", "domain": "a.example.com"})
    sync(live)
    cursor = db.scalar(select(Integration.cursors))
    hubspot.fail = [httpx.Response(200, json={"results": []}), httpx.Response(401)]
    sync(live)
    db.expire_all()
    assert db.scalar(select(Integration.cursors)) == cursor
