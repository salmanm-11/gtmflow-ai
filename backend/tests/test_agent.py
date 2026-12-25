import pytest

from app.core.errors import IntegrationError
from tests.conftest import HOT

ORDER = ["input_validation", "data_enrichment", "company_research", "signal_detection", "product_fit", "lead_scoring", "outreach_generation", "quality_validation", "human_approval"]


def run(api, lead):
    ex = api.ok("POST", "/agent/run", json={"lead_id": lead["id"]})
    return api.ok("GET", f"/executions/{ex['id']}")


def names(ex):
    return [s["name"] for s in ex["steps"]]


def test_agent_waits_for_approval_then_updates_crm(api):
    lead = api.lead(**HOT)
    ex = run(api, lead)
    assert ex["status"] == "waiting_approval" and names(ex) == ORDER and ex["steps"][-1]["status"] == "waiting"
    assert api.ok("GET", f"/leads/{lead['id']}")["external_crm_id"] is None  # nothing is written before approval
    assert api("POST", "/agent/run", json={"lead_id": lead["id"]}).status_code == 409
    api.ok("POST", f"/agent/{ex['id']}/decision", json={"approved": True, "note": "Looks good"})
    done = api.ok("GET", f"/executions/{ex['id']}")
    assert done["status"] == "completed" and names(done) == [*ORDER, "crm_update", "notification"] and done["result"]["outcome"] == "approved"
    assert api.ok("GET", f"/leads/{lead['id']}")["external_crm_id"].startswith("demo-")
    assert {d["status"] for d in api.ok("GET", "/outreach")["items"]} == {"approved"}
    assert api("POST", f"/agent/{ex['id']}/decision", json={"approved": True}).status_code == 409


def test_rejection_skips_crm(api):
    ex = run(api, api.lead(**HOT))
    api.ok("POST", f"/agent/{ex['id']}/decision", json={"approved": False})
    done = api.ok("GET", f"/executions/{ex['id']}")
    assert "crm_update" not in names(done) and done["result"]["outcome"] == "rejected"
    assert {d["status"] for d in api.ok("GET", "/outreach")["items"]} == {"rejected"}


def test_low_priority_leads_skip_outreach(api):
    ex = run(api, api.lead())
    assert ex["status"] == "completed" and ex["result"]["outcome"] == "low_priority" and "outreach_generation" not in names(ex)


def test_failure_resumes_from_checkpoint(api, monkeypatch):
    from app.services import ai

    real, calls = ai.generate_outreach, []

    def flaky(*a, **k):
        calls.append(1)
        if len(calls) == 1:
            raise IntegrationError("Gemini is unavailable", retryable=True)
        return real(*a, **k)

    monkeypatch.setattr(ai, "generate_outreach", flaky)
    ex = run(api, api.lead(**HOT))
    assert ex["status"] == "failed" and ex["error"] == "Gemini is unavailable" and ex["steps"][-1]["status"] == "failed"
    api.ok("POST", f"/executions/{ex['id']}/retry")
    again = api.ok("GET", f"/executions/{ex['id']}")
    assert again["status"] == "waiting_approval"
    assert next(s for s in again["steps"] if s["name"] == "company_research")["runs"] == 1  # finished steps are not repeated
    assert api.ok("GET", "/research")["total"] == 1


def test_quality_check_regenerates_once(api, monkeypatch):
    from app.services import ai

    monkeypatch.setattr(ai, "check_outreach", lambda *_: ["Unsupported claim"])
    ex = run(api, api.lead(**HOT))
    assert next(s for s in ex["steps"] if s["name"] == "outreach_generation")["runs"] == 2
    assert ex["status"] == "waiting_approval" and ex["result"]["warnings"] == ["Unsupported claim"]
    assert api.ok("GET", "/outreach")["total"] == 2  # the first attempt was replaced


def test_cancel(api):
    ex = run(api, api.lead(**HOT))
    assert api.ok("POST", f"/executions/{ex['id']}/cancel")["status"] == "cancelled"
    assert api("POST", f"/executions/{ex['id']}/cancel").status_code == 409
    assert api("POST", f"/agent/{ex['id']}/decision", json={"approved": True}).status_code == 409


def test_cancel_while_running_stops_at_next_node(api, db, monkeypatch):
    from uuid import UUID

    from app.database.session import session_scope
    from app.models import WorkflowExecution
    from app.services import ai

    real = ai.research_company

    def cancel_now(*a, **k):
        with session_scope() as other:
            other.query(WorkflowExecution).filter_by(kind="research_agent").update({"status": "cancelled"})
        return real(*a, **k)

    monkeypatch.setattr(ai, "research_company", cancel_now)
    ex = api.ok("POST", "/agent/run", json={"lead_id": api.lead(**HOT)["id"]})
    row = db.get(WorkflowExecution, UUID(ex["id"]))
    assert row.status == "cancelled" and [s["name"] for s in row.steps][-1] == "company_research"


def test_graph_lists_eleven_nodes(api):
    assert len(api.ok("GET", "/agent/nodes")) == 11


@pytest.mark.parametrize("path", ["/executions/{}/retry"])
def test_only_failed_runs_can_be_retried(api, path):
    ex = run(api, api.lead(**HOT))
    assert api("POST", path.format(ex["id"])).status_code == 409
