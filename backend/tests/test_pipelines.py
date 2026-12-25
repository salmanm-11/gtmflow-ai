import json

import httpx
import pytest
from sqlalchemy import func, select

from app.core.errors import Invalid
from app.models import Account, DataSource, Lead, PipelineRun
from app.pipelines import extract
from app.pipelines.synthetic import synthetic_rows
from app.pipelines.transform import transform
from app.utils import normalize as n

CSV = """First Name,Last Name,Email,Company,Phone,Country,Employees,Job Title
ada,OKAFOR, Ada.Okafor@Aster.example.com ,Aster Cloud Inc.,+1 (202) 555-0100,usa,"1,200",VP of Sales
Ada,Okafor,ada.okafor@aster.example.com,Aster Cloud,,,,
Adaa,Okafor,a.okafor@aster.example.com,Aster Cloud,,,,
Bad,Email,not-an-email,Blue Labs,,,,
,,nobody@blue.example.com,,,,,
Ben,Lin,ben.lin@blue.example.com,Blue Labs LLC,,UK,75,Founder
"""


def upload(api, content, name="leads.csv", **headers):
    return api("POST", "/leads/import", files={"file": (name, content)}, headers=headers)


@pytest.mark.parametrize("fn,raw,want", [
    (n.normalize_email, " Ann.B@Example.COM ", "ann.b@example.com"), (n.normalize_email, "a@b", None), (n.normalize_email, "a b@", None),
    (n.normalize_phone, "0044 20 7946 0000 ext 12", "+442079460000"), (n.normalize_phone, "12", None),
    (n.normalize_domain, "https://www.Acme.example.com/path?q=1", "acme.example.com"), (n.normalize_domain, "http://[bad", None), (n.normalize_domain, "localhost", None),
    (n.company_key, "Acme, Inc.", "acme"), (n.company_key, "ACME  Holdings Pvt Ltd", "acme holdings"), (n.normalize_country, "U.S.A.", "United States"),
    (n.normalize_industry, "software", "SaaS"), (n.normalize_size, "1,200", "1001-5000"), (n.normalize_size, "51 - 200", "51-200"), (n.normalize_size, "many", None),
    (n.normalize_size, "9000", "5000+"), (n.clean, "  N/A ", None), (n.clean_company, "BLUE LABS", "Blue Labs")])
def test_normalizers(fn, raw, want):
    assert fn(raw) == want


def test_company_domain_ignores_freemail():
    assert n.company_domain(None, "x@gmail.com") is None
    assert n.company_domain(None, "x@acme.example.com") == "acme.example.com"


def test_transform_validates_and_deduplicates():
    result = transform(extract.read_csv(CSV.encode()), "csv_import")
    assert [r["email"] for r in result.records] == ["ada.okafor@aster.example.com", "ben.lin@blue.example.com"]
    ada = result.records[0]
    assert (ada["first_name"], ada["last_name"], ada["company_size"], ada["location"], ada["phone"]) == ("Ada", "Okafor", "1001-5000", "United States", "+12025550100")
    assert result.count("duplicate") == 1 and result.count("possible_duplicate") == 1 and result.count("rejected") == 2
    assert "Invalid email address" in next(i for i in result.issues if i.row_number == 4).reasons
    assert 0 < ada["data_quality"] <= 100


def test_import_end_to_end_and_idempotent(api, db):
    first = upload(api, CSV)
    assert first.status_code == 202
    run = api.ok("GET", f"/pipelines/{first.json()['id']}")
    assert (run["status"], run["extracted"], run["inserted"], run["duplicates"], run["failed"]) == ("partial", 6, 2, 2, 2)
    again = api.ok("GET", f"/pipelines/{upload(api, CSV).json()['id']}")
    assert (again["inserted"], again["updated"], again["duplicates"]) == (0, 0, 4)
    assert db.scalar(select(func.count()).select_from(Lead)) == 2 and db.scalar(select(func.count()).select_from(Account)) == 2
    errors = api.ok("GET", f"/pipelines/{run['id']}/errors?kind=rejected")
    assert errors["total"] == 2 and errors["items"][0]["raw"]["Email"] == "not-an-email"
    assert all(lead["score"] is not None for lead in api.ok("GET", "/leads")["items"])


def test_import_updates_changed_rows(api):
    upload(api, "first name,email,company\nAda,ada@aster.example.com,Aster\n")
    run = upload(api, "first name,email,company,title\nAda,ada@aster.example.com,Aster,CEO\n").json()
    assert api.ok("GET", f"/pipelines/{run['id']}")["updated"] == 1
    assert api.ok("GET", "/leads")["items"][0]["job_title"] == "CEO"


def test_import_key_returns_same_run(api):
    a, b = (upload(api, CSV, **{"Idempotency-Key": "k1"}).json()["id"] for _ in range(2))
    assert a == b


@pytest.mark.parametrize("content,name", [(b"", "a.csv"), (b"\x00\x01\x02", "a.csv"), (b"a,b\n", "a.csv"), (b"{not json", "a.json"), (b"[1,2]", "a.json"), (b"x", "a.exe")])
def test_invalid_files_are_rejected(api, content, name):
    response = upload(api, content, name)
    assert response.status_code == 422 and response.json()["error"]["message"]


def test_json_import_and_size_limits(api, monkeypatch):
    from app.core.config import get_settings

    body = json.dumps({"leads": [{"name": "Mei Lin", "email": "mei@lumen.example.com", "company": "Lumen"}]})
    assert api.ok("GET", f"/pipelines/{upload(api, body, 'x.json').json()['id']}")["inserted"] == 1
    monkeypatch.setattr(get_settings(), "max_import_rows", 1)
    assert upload(api, CSV).status_code == 422
    monkeypatch.setattr(get_settings(), "max_upload_mb", 0)
    assert upload(api, CSV).status_code == 422


def test_failed_transaction_rolls_back_and_can_be_retried(api, db, monkeypatch):
    from app.pipelines import runner

    real = runner._store_issues

    def boom(*_):
        raise RuntimeError("disk full")

    monkeypatch.setattr(runner, "_store_issues", boom)
    run = api.ok("GET", f"/pipelines/{upload(api, CSV).json()['id']}")
    assert run["status"] == "failed" and "rolled back" in run["error"]
    assert db.scalar(select(func.count()).select_from(Lead)) == 0
    assert any(x["event"] == "pipeline_failed" for x in api.ok("GET", "/notifications")["items"])
    monkeypatch.setattr(runner, "_store_issues", real)
    api.ok("POST", f"/pipelines/{run['id']}/retry")
    done = api.ok("GET", f"/pipelines/{run['id']}")
    assert (done["status"], done["inserted"], done["attempts"]) == ("partial", 2, 2)
    assert api("POST", f"/pipelines/{run['id']}/retry").status_code == 409


def test_rest_source_pages_retries_and_uses_watermark(monkeypatch):
    calls = []

    def handler(request):
        calls.append(str(request.url))
        if len(calls) == 1:
            return httpx.Response(429, headers={"Retry-After": "0"})
        if "page=2" in str(request.url):
            return httpx.Response(200, json={"data": [{"id": 2}]})
        return httpx.Response(200, json={"data": [{"id": 1}], "next": "/leads?page=2"})

    monkeypatch.setattr("app.utils.retry.backoff_delay", lambda *a: 0)
    rows = extract.fetch_rest("https://api.example.com/leads", since="2026-01-01", transport=httpx.MockTransport(handler), check_url=lambda _: None)
    assert [r["id"] for r in rows] == [1, 2]
    assert "updated_since=2026-01-01" in calls[1]
    evil = httpx.MockTransport(lambda r: httpx.Response(200, json={"data": [], "next": "https://evil.example.net/x"}))
    with pytest.raises(Invalid):
        extract.fetch_rest("https://api.example.com/leads", transport=evil, check_url=lambda _: None)


@pytest.mark.parametrize("url", ["http://example.com", "https://127.0.0.1/x", "https://localhost/x", "https://169.254.169.254/latest", "https://10.0.0.5", "https://u:p@example.com"])
def test_private_urls_are_blocked(api, url):
    assert api("POST", "/pipelines/sources", json={"name": "x", "type": "rest_api", "url": url}).status_code == 422


def test_rest_source_run(api, db, monkeypatch):
    monkeypatch.setattr("app.api.routes.operations.assert_public_url", lambda _: None)
    source = api.ok("POST", "/pipelines/sources", json={"name": "Partner API", "type": "rest_api", "url": "https://api.example.com/leads", "schedule_minutes": 60})
    seen = []
    monkeypatch.setattr(extract, "fetch_rest", lambda url, since, since_param: seen.append(since) or [{"name": "Omar Haddad", "email": "o@fjord.example.com", "company": "Fjord"}])
    for _ in range(2):
        api.ok("POST", "/pipelines/run", json={"source_id": source["id"]})
    assert seen[0] is None and seen[1]
    history = api.ok("GET", f"/pipelines/history?source_id={source['id']}")["items"]
    assert [r["inserted"] for r in history] == [0, 1]


def test_synthetic_source_is_repeatable(api, db):
    source = api.ok("POST", "/pipelines/sources", json={"name": "Feed", "type": "synthetic", "count": 40})
    runs = [api.ok("GET", f"/pipelines/{api.ok('POST', '/pipelines/run', json={'source_id': source['id']})['id']}") for _ in range(2)]
    assert runs[0]["inserted"] > 30 and runs[1]["inserted"] == 0
    assert db.scalar(select(func.count()).select_from(Lead).where(Lead.is_synthetic)) == runs[0]["inserted"]
    assert synthetic_rows(20, 3) == synthetic_rows(20, 3)


def test_source_management(api):
    assert api("POST", "/pipelines/sources", json={"name": "CSV upload", "type": "synthetic"}).status_code == 422
    source = api.ok("POST", "/pipelines/sources", json={"name": "Feed", "type": "synthetic", "count": 5})
    api.ok("PUT", f"/pipelines/sources/{source['id']}", json={"name": "Feed 2", "type": "synthetic", "count": 6, "schedule_minutes": 30})
    rows = {s["name"]: s for s in api.ok("GET", "/pipelines/sources")}
    assert rows["Feed 2"]["next_run_at"]
    assert api("DELETE", f"/pipelines/sources/{rows['CSV upload']['id']}").status_code == 422
    assert api("POST", "/pipelines/run", json={"source_id": rows["CSV upload"]["id"]}).status_code == 422
    api.ok("DELETE", f"/pipelines/sources/{source['id']}")


def test_name_only_account_is_adopted_by_domain(api, db):
    upload(api, "first name,email,company\nAda,ada@gmail.com,Aster Cloud Inc\n")
    upload(api, "first name,email,company\nBen,ben@aster.example.com,Aster Cloud\n")
    accounts = db.scalars(select(Account)).all()
    assert len(accounts) == 1 and accounts[0].domain == "aster.example.com"


def test_scheduler_runs_due_sources_once(api, db):
    from datetime import UTC, datetime, timedelta

    from app.workers.tasks import scheduler_tick

    source = api.ok("POST", "/pipelines/sources", json={"name": "Feed", "type": "synthetic", "count": 5, "schedule_minutes": 60})
    assert scheduler_tick()["sources"] == 0
    row = db.get(DataSource, __import__("uuid").UUID(source["id"]))
    row.next_run_at = datetime.now(UTC) - timedelta(minutes=1)
    db.commit()
    assert scheduler_tick()["sources"] == 1 and scheduler_tick()["sources"] == 0
    assert db.scalar(select(PipelineRun.trigger)) == "schedule"
