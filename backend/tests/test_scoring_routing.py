from datetime import UTC, datetime, timedelta
from types import SimpleNamespace as NS
from uuid import uuid4

import pytest

from app.services.routing import DEFAULT_RULES, Rep, choose_rep
from app.services.scoring import DEFAULT_ICP, DEFAULT_WEIGHTS, classify, score_lead
from app.workflows.conditions import check, matches
from tests.conftest import HOT

NOW = datetime(2026, 1, 1, tzinfo=UTC)


def lead(**kw):
    return NS(**{"job_title": None, "phone": None, "website": None, "industry": None, "company_size": None, "location": None, "annual_revenue_range": None,
                 "score": None, "status": "new", "source": "manual", "classification": None} | kw)


def test_empty_lead_scores_near_zero_and_lists_missing_fields():
    result = score_lead(lead(), [], 0, DEFAULT_WEIGHTS, DEFAULT_ICP, NOW)
    assert result.score == 0 and result.classification == "Low Priority" and len(result.missing) == 7


def test_perfect_lead_scores_100_and_is_deterministic():
    best = lead(**HOT | {"website": "x.example.com"})
    signals = [NS(signal_type="demo_request", confidence="high", occurred_at=NOW)]
    a = score_lead(best, signals, 9, DEFAULT_WEIGHTS, DEFAULT_ICP, NOW)
    assert a == score_lead(best, signals, 9, DEFAULT_WEIGHTS, DEFAULT_ICP, NOW)
    assert a.score == sum(f.points for f in a.factors) and a.score >= 94 and a.priority.startswith("P1")


def test_old_signals_decay():
    def points(days):
        s = [NS(signal_type="funding", confidence="high", occurred_at=NOW - timedelta(days=days))]
        return next(f.points for f in score_lead(lead(), s, 0, DEFAULT_WEIGHTS, DEFAULT_ICP, NOW).factors if f.key == "intent_signals")

    assert points(1) > points(45) > points(120) == 0


@pytest.mark.parametrize("score,label", [(100, "Hot"), (80, "Hot"), (79, "Warm"), (60, "Warm"), (59, "Nurture"), (40, "Nurture"), (39, "Low Priority"), (0, "Low Priority")])
def test_classification_boundaries(score, label):
    assert classify(score) == label


def rep(name, **kw):
    return Rep(**{"user_id": uuid4(), "name": name, "territories": [], "industries": [], "capacity": 10, "available": True, "workload": 0, "last_assigned_at": None} | kw)


def test_routing_priorities():
    owner, local, expert = rep("Owner"), rep("Local", territories=["India"]), rep("Expert", industries=["SaaS"])
    reps, target = [owner, local, expert], lead(location="India", industry="SaaS")
    assert choose_rep(target, owner.user_id, reps, DEFAULT_RULES).rep is owner
    decision = choose_rep(target, None, reps, DEFAULT_RULES)
    assert decision.rep is local and "covers India" in decision.reason
    local.available = False
    assert choose_rep(target, None, reps, DEFAULT_RULES).rep is expert
    expert.workload = 10
    assert choose_rep(target, None, reps, DEFAULT_RULES).rule == "Round robin fallback"
    assert choose_rep(target, None, [], DEFAULT_RULES) is None


def test_least_loaded_and_rule_conditions():
    a, b = rep("A", workload=5), rep("B", workload=2)
    rules = [{"name": "Big", "strategy": "least_loaded", "conditions": [{"field": "company_size", "op": "gte", "value": "1001-5000"}]}]
    assert choose_rep(lead(company_size="5000+"), None, [a, b], rules).rep is b
    assert choose_rep(lead(company_size="1-10"), None, [a, b], rules) is None
    rules[0] |= {"conditions": [], "assignee_ids": [str(a.user_id)]}
    assert choose_rep(lead(), None, [a, b], rules).rep is a


def test_round_robin_spreads_work(api, member):
    api.ok("PATCH", f"/members/{api.ok('GET', '/members')[0]['id']}", json={"receives_leads": False})
    member("account_executive", "Rep One"), member("account_executive", "Rep Two")
    names = [api.lead(n, "Reid", f"Org {n}")["assigned_to"]["full_name"] for n in ("Ada", "Ben", "Cleo", "Dina")]
    assert sorted(names) == ["Rep One", "Rep One", "Rep Two", "Rep Two"]


@pytest.mark.parametrize("op,value,want", [
    ("gt", 80, True), ("gte", 85, True), ("lt", 80, False), ("lte", 85, True), ("eq", 85, True), ("neq", 85, False), ("in", ["85", "9"], True), ("gt", "abc", False)])
def test_conditions(op, value, want):
    assert check({"field": "score", "op": op, "value": value}, {"score": 85}) is want


def test_unknown_condition_fields_never_match():
    assert not check({"field": "__class__", "op": "eq", "value": 1}, {"__class__": 1})
    assert not matches([{"field": "industry", "op": "eq", "value": "SaaS"}], {})


def test_scoring_api_and_config(api):
    item = api.lead(**HOT)
    detail = api.ok("GET", f"/scoring/{item['id']}")
    assert sum(f["points"] for f in detail["current"]["breakdown"]) == detail["current"]["score"]
    config = api.ok("GET", "/scoring/config")
    weights = dict.fromkeys(config["weights"], 0) | {"authority": 100}
    assert api("PUT", "/scoring/config", json={"weights": weights | {"authority": 99}, "icp": config["icp"]}).status_code == 422
    assert api("PUT", "/scoring/config", json={"weights": weights, "icp": {"evil": 1}}).status_code == 422
    api.ok("PUT", "/scoring/config", json={"weights": weights, "icp": config["icp"]})
    assert api.ok("GET", f"/leads/{item['id']}")["score"] == 100
    assert len(api.ok("GET", f"/scoring/{item['id']}")["history"]) == 2
    explained = api.ok("POST", f"/scoring/{item['id']}/explain")
    assert "100 out of 100" in explained["summary"] and explained["provider"] == "demo"
    api.ok("POST", "/scoring/calculate", json={"lead_ids": [item["id"]]})
    api.ok("POST", "/scoring/calculate", json={"all_leads": True})
    assert api("POST", "/scoring/calculate", json={}).status_code == 422


def test_routing_rule_api(api):
    rules = api.ok("GET", "/routing/rules")
    assert [r["strategy"] for r in rules] == ["account_owner", "territory", "industry", "round_robin"]
    body = {"name": "VIP", "strategy": "least_loaded", "priority": 5, "conditions": [{"field": "score", "op": "gte", "value": 80}], "assignee_ids": [api.user_id]}
    rule = api.ok("POST", "/routing/rules", json=body)
    assert api("POST", "/routing/rules", json=body | {"assignee_ids": [str(uuid4())]}).status_code == 422
    assert api("POST", "/routing/rules", json=body | {"conditions": [{"field": "password", "op": "eq", "value": 1}]}).status_code == 422
    assert api.ok("PUT", f"/routing/rules/{rule['id']}", json=body | {"enabled": False})["enabled"] is False
    api.ok("DELETE", f"/routing/rules/{rule['id']}")


def test_signals_dedupe_rescore_and_playbook(api):
    item = api.lead(**HOT)
    body = {"account_id": item["account_id"], "lead_id": item["id"], "signal_type": "demo_request", "description": "Asked for a demo", "confidence": "high"}
    assert api.ok("POST", "/signals", json=body)["priority"] == "high"
    assert api("POST", "/signals", json=body).status_code == 409
    assert api.ok("GET", f"/leads/{item['id']}")["score"] > item["score"]
    assert api.ok("GET", "/research")["total"] == 1 and api.ok("GET", "/outreach")["total"] == 2
    alerts = [x for x in api.ok("GET", "/notifications")["items"] if x["event"] == "buying_signal"]
    assert len(alerts) == 1
    assert api("POST", "/signals", json=body | {"occurred_at": "2999-01-01T00:00:00Z"}).status_code == 422
    assert api.ok("GET", "/signals?priority=high")["total"] == 1
