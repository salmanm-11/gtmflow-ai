import csv
import io

import pytest

from tests.conftest import HOT


def test_crud(api):
    lead = api.lead(**HOT)
    assert lead["score"] >= 60 and lead["account_id"]
    got = api.ok("PATCH", f"/leads/{lead['id']}", json={"job_title": "Analyst", "phone": "+1 202 555 0111", "notes": "hello"})
    assert got["phone"] == "+12025550111" and got["score"] < lead["score"]
    assert api("PATCH", f"/leads/{lead['id']}", json={"phone": "12"}).status_code == 422
    assert api("PATCH", f"/leads/{lead['id']}", json={"first_name": None}).status_code == 422
    assert api("PATCH", f"/leads/{lead['id']}", json={"workspace_id": "x"}).status_code == 422
    kinds = {a["type"] for a in api.ok("GET", f"/leads/{lead['id']}/activities")["items"]}
    assert {"lead_created", "lead_updated"} <= kinds
    assert api("DELETE", f"/leads/{lead['id']}").status_code == 204
    missing = api("GET", f"/leads/{lead['id']}")
    assert missing.status_code == 404 and missing.json()["error"]["request_id"] == missing.headers["x-request-id"]


def test_duplicates_are_refused(api):
    api.lead()
    body = {"first_name": "Ada", "last_name": "Okafor", "company_name": "Aster Cloud", "email": "ada.okafor@aster-cloud.example.com"}
    assert api("POST", "/leads", json=body).json()["error"]["code"] == "duplicate_lead"
    assert api("POST", "/leads", json=body | {"email": "aokafor@aster-cloud.example.com"}).json()["error"]["code"] == "possible_duplicate"
    second = api.lead("Ben", "Lin")
    assert api("PATCH", f"/leads/{second['id']}", json={"email": "ada.okafor@aster-cloud.example.com"}).status_code == 409


def test_filter_sort_page_search(api):
    for i, name in enumerate(["Ada", "Ben", "Cleo", "Dina"]):
        api.lead(name, "Reid", f"Org {i}", industry="SaaS" if i % 2 else "Energy", job_title="CEO" if i == 3 else None)
    assert api.ok("GET", "/leads?industry=SaaS")["total"] == 2
    page = api.ok("GET", "/leads?sort=first_name&order=asc&page_size=2&page=2")
    assert [x["first_name"] for x in page["items"]] == ["Cleo", "Dina"] and page["total"] == 4
    assert api.ok("GET", "/leads?q=ben reid")["total"] == 1
    assert api.ok("GET", "/leads?q=%25")["total"] == 0
    assert api.ok("GET", "/leads?min_score=99")["total"] == 0
    assert api.ok("GET", "/leads?assigned_to=garbage")["total"] == 0
    assert api.ok("GET", "/leads?created_from=2020-01-01&created_to=2020-01-02")["total"] == 0
    assert api("GET", "/leads?sort=password").status_code == 422
    assert api.ok("GET", "/search?q=cleo")[0]["type"] == "lead"


def test_export_escapes_formulas(api):
    api.lead(notes="=HYPERLINK(1)", phone="+12025550100")
    rows = list(csv.DictReader(io.StringIO(api("GET", "/leads/export").text)))
    assert rows[0]["notes"] == "'=HYPERLINK(1)" and rows[0]["phone"] == "+12025550100"


@pytest.mark.parametrize("action,extra", [("status", {"status": "contacted"}), ("score", {}), ("auto_route", {}), ("delete", {})])
def test_bulk(api, action, extra):
    ids = [api.lead(n, "Reid", f"Org {n}")["id"] for n in ("Ada", "Ben")]
    api.ok("POST", "/leads/bulk", json={"lead_ids": ids, "action": action, **extra})
    items = api.ok("GET", "/leads")["items"]
    assert len(items) == (0 if action == "delete" else 2)
    if action == "status":
        assert {x["status"] for x in items} == {"contacted"}


def test_notes_enrich_and_assignment(api, member):
    api.lead("Zed", "Hale", industry="SaaS", company_size="51-200", location="India")
    lead = api.lead("Ada", "Okafor")
    api.ok("POST", f"/leads/{lead['id']}/notes", json={"text": "Met at event"})
    assert api.ok("GET", f"/leads/{lead['id']}/activities?kind=note")["total"] == 1
    assert "industry" in api.ok("POST", f"/leads/{lead['id']}/enrich")["message"].lower()
    assert "no extra data" in api.ok("POST", f"/leads/{lead['id']}/enrich")["message"]
    rep = member("account_executive")
    assert api.ok("POST", f"/leads/{lead['id']}/assign", json={"user_id": rep.user_id})["assigned_to"]["full_name"] == "Rep One"
    history = api.ok("GET", f"/leads/{lead['id']}/assignments")
    assert history[0]["to"] == "Rep One" and history[0]["rule"] == "Manual assignment"
    assert any(x["event"] == "lead_assigned" for x in rep.ok("GET", "/notifications")["items"])
    assert api("POST", f"/leads/{lead['id']}/assign", json={"user_id": lead["id"]}).status_code == 422


def test_accounts_contacts_committee(api):
    account = api.ok("POST", "/accounts", json={"name": "Kestrel Labs", "domain": "https://kestrel.example.com", "industry": "software"})
    assert account["industry"] == "SaaS" and account["domain"] == "kestrel.example.com"
    assert api("POST", "/accounts", json={"name": "Other", "domain": "kestrel.example.com"}).status_code == 409
    api.ok("POST", "/accounts", json={"name": "Solo Ltd"})
    assert api("POST", "/accounts", json={"name": "Solo"}).status_code == 409
    contact = api.ok("POST", "/contacts", json={"first_name": "Mei", "email": "mei@kestrel.example.com", "account_id": account["id"]})
    assert api("POST", "/contacts", json={"first_name": "Mei", "email": "mei@kestrel.example.com"}).status_code == 409
    assert api.ok("PATCH", f"/contacts/{contact['id']}", json={"phone": "+1 202 555 0100"})["phone"] == "+12025550100"
    seat = api.ok("POST", f"/accounts/{account['id']}/committee", json={"contact_id": contact["id"], "role": "champion"})
    detail = api.ok("GET", f"/accounts/{account['id']}")
    assert detail["committee"][0]["role"] == "champion" and len(detail["contacts"]) == 1
    api.ok("DELETE", f"/committee-members/{seat['id']}")
    assert api.ok("PATCH", f"/accounts/{account['id']}", json={"country": "UK"})["country"] == "United Kingdom"
    assert api.ok("GET", "/accounts?q=kestrel&sort=created_at&order=desc")["total"] == 1
    assert api.ok("GET", "/contacts?q=mei")["total"] == 1
    api.ok("DELETE", f"/contacts/{contact['id']}")
    api.ok("DELETE", f"/accounts/{account['id']}")


def test_opportunity_lifecycle(api, member):
    lead = api.lead(**HOT)
    opp = api.ok("POST", "/opportunities", json={"name": "Rollout", "account_id": lead["account_id"], "lead_id": lead["id"], "amount": "10000"})
    assert opp["probability"] == 5 and opp["weighted_amount"] == 500
    moved = api.ok("PATCH", f"/opportunities/{opp['id']}", json={"stage": "proposal"})
    assert moved["probability"] == 60
    step = api.ok("POST", f"/opportunities/{opp['id']}/next-step")
    assert step["provider"] == "demo" and step["next_action"]
    api.ok("PATCH", f"/opportunities/{opp['id']}", json={"stage": "closed_won"})
    assert [h["to_stage"] for h in api.ok("GET", f"/opportunities/{opp['id']}/history")] == ["closed_won", "proposal", "new_lead"]
    assert api.ok("GET", f"/leads/{lead['id']}")["status"] == "converted"
    assert len(api.ok("GET", "/opportunities?q=roll&stage=closed_won&min_amount=1")) == 1
    assert api("POST", "/opportunities", json={"name": "x", "account_id": lead["account_id"], "amount": -1}).status_code == 422
    assert member("bdr")("PATCH", f"/opportunities/{opp['id']}", json={"stage": "discovery"}).status_code == 403
    api.ok("DELETE", f"/opportunities/{opp['id']}")
