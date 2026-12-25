"""LangGraph research agent: 11 nodes, durable checkpoints, conditional routing and human approval."""

import uuid
from collections.abc import Callable
from functools import lru_cache
from typing import Any, TypedDict

from langgraph.checkpoint.postgres import PostgresSaver
from langgraph.errors import GraphBubbleUp
from langgraph.graph import END, START, StateGraph
from langgraph.types import interrupt
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.recorder import record_step
from app.core.config import get_settings
from app.core.errors import NotFound
from app.database.session import session_scope
from app.models import BuyingSignal, Lead, OutreachDraft, ResearchReport, Workspace
from app.pipelines.transform import is_same_person
from app.services import ai
from app.services.crm import push_lead
from app.services.leads import enrich_from_account
from app.services.notifications import notify
from app.services.scoring import score_leads
from app.services.signals import add_signal
from app.utils.normalize import normalize_email

MAX_OUTREACH_ATTEMPTS = 2


class AgentState(TypedDict, total=False):
    execution_id: str
    workspace_id: str
    lead_id: str
    user_id: str | None
    product: str | None
    valid: bool
    issues: list[str]
    possible_duplicates: list[str]
    enriched: list[str]
    research_id: str
    signals: list[str]
    product_fit: str
    score: int
    classification: str
    draft_ids: list[str]
    outreach_attempts: int
    warnings: list[str]
    approved: bool
    approval_note: str
    crm: dict[str, Any]
    outcome: str


NodeFn = Callable[[Session, AgentState, Lead], dict[str, Any]]
NODES: list[tuple[str, str, NodeFn]] = []


def node(name: str, label: str) -> Callable[[NodeFn], NodeFn]:
    def register(fn: NodeFn) -> NodeFn:
        NODES.append((name, label, fn))
        return fn

    return register


def _wrap(name: str, label: str, fn: NodeFn) -> Callable[[AgentState], dict[str, Any]]:
    """Each node runs in its own transaction and leaves a trace the UI can draw."""

    def run(state: AgentState) -> dict[str, Any]:
        record_step(state["execution_id"], name, label, "running")
        try:
            with session_scope() as db:
                lead = db.scalar(select(Lead).where(Lead.id == uuid.UUID(state["lead_id"]),
                                                    Lead.workspace_id == uuid.UUID(state["workspace_id"])))
                if lead is None:
                    raise NotFound("The lead was deleted while the agent was running")
                output = fn(db, state, lead)
        except GraphBubbleUp:
            record_step(state["execution_id"], name, label, "waiting", "Waiting for human approval")
            raise
        except Exception as exc:
            record_step(state["execution_id"], name, label, "failed", getattr(exc, "message", type(exc).__name__))
            raise
        record_step(state["execution_id"], name, label, "completed", output.pop("_detail", ""))
        return output

    return run


def _user(state: AgentState) -> uuid.UUID | None:
    return uuid.UUID(state["user_id"]) if state.get("user_id") else None


@node("input_validation", "Input validation")
def input_validation(db: Session, state: AgentState, lead: Lead) -> dict[str, Any]:
    issues = [msg for bad, msg in ((not normalize_email(lead.email), "Email is not valid"),
                                   (not lead.company_name.strip(), "Company name is missing")) if bad]
    me = {"first_name": lead.first_name, "last_name": lead.last_name}
    duplicates = [str(i) for i, first, last in db.execute(select(Lead.id, Lead.first_name, Lead.last_name).where(
        Lead.workspace_id == lead.workspace_id, Lead.account_id == lead.account_id, Lead.account_id.is_not(None), Lead.id != lead.id))
        if is_same_person(me, {"first_name": first, "last_name": last})]
    return {"valid": not issues, "issues": issues, "possible_duplicates": duplicates,
            "_detail": "; ".join(issues) or f"Valid. {len(duplicates)} possible duplicate(s)."}


@node("data_enrichment", "Data enrichment")
def data_enrichment(db: Session, state: AgentState, lead: Lead) -> dict[str, Any]:
    filled = enrich_from_account(db, lead)
    return {"enriched": filled, "_detail": f"Filled: {', '.join(filled)}" if filled else "No gaps could be filled from account data."}


@node("company_research", "Company research")
def company_research(db: Session, state: AgentState, lead: Lead) -> dict[str, Any]:
    workspace = db.get_one(Workspace, lead.workspace_id)
    report = ai.research_company(db, workspace, ai.lead_research_inputs(lead, state.get("product")), user_id=_user(state), lead=lead)
    label = "simulated" if report.provider == "demo" else report.model
    return {"research_id": str(report.id), "_detail": f"Report created ({label}, {report.evidence_quality} evidence)."}


@node("signal_detection", "Buying signal detection")
def signal_detection(db: Session, state: AgentState, lead: Lead) -> dict[str, Any]:
    report = db.get_one(ResearchReport, uuid.UUID(state["research_id"]))
    if lead.account:
        for found in report.report["buying_signals"]:
            if found["source"] != "workspace":  # workspace signals are already stored
                add_signal(db, lead.workspace_id, lead.account, signal_type=found["signal_type"], description=found["description"],
                           source=found["source"], confidence=found["confidence"], priority="medium", depth=1)
    names = sorted(set(db.scalars(select(BuyingSignal.signal_type).where(BuyingSignal.account_id == lead.account_id)))) if lead.account_id else []
    return {"signals": names, "_detail": f"Signals: {', '.join(names).replace('_', ' ')}" if names else "No signals found."}


@node("product_fit", "Product fit analysis")
def product_fit(db: Session, state: AgentState, lead: Lead) -> dict[str, Any]:
    report = db.get_one(ResearchReport, uuid.UUID(state["research_id"])).report
    return {"product_fit": report["product_fit_rating"], "_detail": report["product_fit_analysis"]}


@node("lead_scoring", "Lead scoring")
def lead_scoring(db: Session, state: AgentState, lead: Lead) -> dict[str, Any]:
    _, result = score_leads(db, lead.workspace_id, [lead.id], "research_agent", depth=1)[0]
    return {"score": result.score, "classification": result.classification, "_detail": f"{result.score}/100 ({result.classification})."}


@node("outreach_generation", "Outreach generation")
def outreach_generation(db: Session, state: AgentState, lead: Lead) -> dict[str, Any]:
    attempt = state.get("outreach_attempts", 0) + 1
    for old in state.get("draft_ids", []):  # replace drafts that failed the quality check
        if (draft := db.get(OutreachDraft, uuid.UUID(old))) and draft.status == "draft":
            db.delete(draft)
    params = {"product": state.get("product")} | ({"avoid": state["warnings"]} if state.get("warnings") else {})
    drafts = ai.generate_outreach(db, db.get_one(Workspace, lead.workspace_id), lead, params, user_id=_user(state),
                                  research=db.get(ResearchReport, uuid.UUID(state["research_id"])), use_cache=attempt == 1)
    return {"draft_ids": [str(d.id) for d in drafts], "outreach_attempts": attempt, "_detail": f"{len(drafts)} draft(s), attempt {attempt}."}


@node("quality_validation", "Quality validation")
def quality_validation(db: Session, state: AgentState, lead: Lead) -> dict[str, Any]:
    drafts = db.scalars(select(OutreachDraft).where(OutreachDraft.id.in_([uuid.UUID(i) for i in state["draft_ids"]])))
    warnings = sorted({w for d in drafts for w in d.warnings})
    return {"warnings": warnings, "_detail": "; ".join(warnings) or "All drafts passed the claim checks."}


@node("human_approval", "Human approval")
def human_approval(db: Session, state: AgentState, lead: Lead) -> dict[str, Any]:
    decision = interrupt({"lead": lead.full_name, "score": state["score"], "draft_ids": state["draft_ids"], "warnings": state["warnings"]})
    approved = bool(decision["approved"])
    for draft in db.scalars(select(OutreachDraft).where(OutreachDraft.id.in_([uuid.UUID(i) for i in state["draft_ids"]]))):
        if draft.status == "draft":
            draft.status = "approved" if approved else "rejected"
    note = decision.get("note") or ""
    return {"approved": approved, "approval_note": note,
            "_detail": f"{'Approved' if approved else 'Rejected'} by {decision['by']}." + (f" Note: {note}" if note else "")}


@node("crm_update", "CRM update")
def crm_update(db: Session, state: AgentState, lead: Lead) -> dict[str, Any]:
    result = push_lead(db, db.get_one(Workspace, lead.workspace_id), lead, approved=True, note="Approved in the research agent")
    target = "HubSpot" if result["mode"] == "live" else "the demo CRM"
    return {"crm": result, "outcome": "approved", "_detail": f"Lead {result['operation']} in {target}."}


@node("notification", "Notification")
def notification(db: Session, state: AgentState, lead: Lead) -> dict[str, Any]:
    outcome = state.get("outcome") or ("invalid" if not state["valid"] else "rejected" if state.get("approved") is False else "low_priority")
    text = {"approved": "Approved and synced to the CRM. Outreach drafts are ready to use.", "rejected": "The outreach drafts were rejected.",
            "low_priority": f"Score {state.get('score')}/100. Outreach was skipped for this low-priority lead.",
            "invalid": "; ".join(state["issues"])}[outcome]
    notify(db, lead.workspace_id, "research_completed", f"Research agent finished: {lead.company_name}", body=text,
           user_id=lead.assigned_to_id, link=f"/leads/{lead.id}", dedupe_key=f"agent:{state['execution_id']}")
    return {"outcome": outcome, "_detail": f"{lead.assigned_to.full_name if lead.assigned_to else 'The workspace'} was notified."}


def after_validation(state: AgentState) -> str:
    return "data_enrichment" if state["valid"] else "notification"


def after_scoring(state: AgentState) -> str:
    return "notification" if state["classification"] == "Low Priority" else "outreach_generation"


def after_quality(state: AgentState) -> str:
    retry = state["warnings"] and state["outreach_attempts"] < MAX_OUTREACH_ATTEMPTS
    return "outreach_generation" if retry else "human_approval"


def after_approval(state: AgentState) -> str:
    return "crm_update" if state["approved"] else "notification"


def build_graph() -> StateGraph:
    graph = StateGraph(AgentState)
    for name, label, fn in NODES:
        graph.add_node(name, _wrap(name, label, fn))  # type: ignore[call-overload]
    graph.add_edge(START, "input_validation")
    graph.add_conditional_edges("input_validation", after_validation, ["data_enrichment", "notification"])
    for a, b in (("data_enrichment", "company_research"), ("company_research", "signal_detection"), ("signal_detection", "product_fit"),
                 ("product_fit", "lead_scoring"), ("outreach_generation", "quality_validation"), ("crm_update", "notification"),
                 ("notification", END)):
        graph.add_edge(a, b)
    graph.add_conditional_edges("lead_scoring", after_scoring, ["outreach_generation", "notification"])
    graph.add_conditional_edges("quality_validation", after_quality, ["outreach_generation", "human_approval"])
    graph.add_conditional_edges("human_approval", after_approval, ["crm_update", "notification"])
    return graph


@lru_cache
def _pool() -> Any:
    return ConnectionPool(get_settings().psycopg_url, min_size=0, max_size=6, open=True, check=ConnectionPool.check_connection,
                          kwargs={"autocommit": True, "prepare_threshold": 0, "row_factory": dict_row})


@lru_cache
def compiled() -> Any:
    return build_graph().compile(checkpointer=PostgresSaver(_pool()))


def setup_checkpoints() -> None:
    PostgresSaver(_pool()).setup()


def close() -> None:
    if _pool.cache_info().currsize:
        _pool().close()
        _pool.cache_clear()
        compiled.cache_clear()
