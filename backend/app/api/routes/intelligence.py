"""AI research, outreach, scoring and routing."""

import uuid
from datetime import UTC, datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select

from app.agents import service as agent
from app.agents.graph import NODES
from app.api.deps import Context, Ctx, Paging, ai_limited, require
from app.api.routes.automations import get_execution
from app.core.config import get_settings
from app.core.errors import Conflict, Invalid, NotFound
from app.database.session import enqueue
from app.models import Account, Lead, LeadScore, LLMUsage, OutreachDraft, ResearchReport, RoutingRule, WorkspaceMember
from app.schemas.common import Message, Paged
from app.schemas.crm import ScoreOut
from app.schemas.ops import (
    AgentIn,
    DecisionIn,
    DraftOut,
    DraftPatch,
    ExecutionOut,
    OutreachIn,
    ReportOut,
    ReportSummary,
    ResearchIn,
    RuleIn,
    RuleOut,
    ScoreIn,
    ScoringConfig,
)
from app.services import ai
from app.services.audit import audit, log_activity
from app.services.crm import push_lead
from app.services.scoring import DEFAULT_ICP, LABELS, score_leads, scoring_config

router = APIRouter()
AI = Annotated[Ctx, Depends(ai_limited)]
Approver = Annotated[Ctx, Depends(require("ai:approve"))]
Scoring = Annotated[Ctx, Depends(require("scoring:configure"))]
Routing = Annotated[Ctx, Depends(require("routing:configure"))]


# --- research ---
@router.post("/research/generate", status_code=201, response_model=ReportOut, tags=["AI research"])
def generate_research(body: ResearchIn, ctx: AI):
    lead, account = ctx.optional(Lead, body.lead_id), ctx.optional(Account, body.account_id)
    inputs = body.model_dump(exclude={"lead_id", "account_id", "force"}, exclude_none=True)
    report = ai.research_company(ctx.db, ctx.workspace, inputs, user_id=ctx.user.id, lead=lead, account=account, force=body.force)
    ctx.db.commit()
    return report


@router.get("/research", response_model=Paged[ReportSummary], tags=["AI research"])
def list_research(ctx: Context, page: Paging, lead_id: uuid.UUID | None = None, q: Annotated[str | None, Query(max_length=100)] = None):
    from app.repositories.leads import like

    query = select(ResearchReport).where(ResearchReport.workspace_id == ctx.ws)
    if lead_id:
        query = query.where(ResearchReport.lead_id == lead_id)
    if q:
        query = query.where(ResearchReport.company_name.ilike(like(q)))
    return page.paginate(ctx.db, query.order_by(ResearchReport.created_at.desc()))


@router.get("/research/usage", tags=["AI research"])
def usage(ctx: Context) -> dict[str, Any]:
    start = datetime.now(UTC).replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    calls, tokens_in, tokens_out, cost = ctx.db.execute(select(
        func.count(), func.coalesce(func.sum(LLMUsage.input_tokens), 0), func.coalesce(func.sum(LLMUsage.output_tokens), 0),
        func.coalesce(func.sum(LLMUsage.cost_usd), 0)).where(LLMUsage.workspace_id == ctx.ws, LLMUsage.created_at >= start)).one()
    return {"calls": calls, "input_tokens": tokens_in, "output_tokens": tokens_out, "estimated_cost_usd": float(cost),
            "budget_usd": get_settings().gemini_monthly_budget_usd, "live": ai.is_live(ctx.workspace)}


@router.get("/research/{report_id}", response_model=ReportOut, tags=["AI research"])
def read_research(report_id: uuid.UUID, ctx: Context):
    return ctx.get(ResearchReport, report_id, "Research report")


@router.post("/research/{report_id}/save-to-crm", response_model=Message, tags=["AI research"])
def save_to_crm(report_id: uuid.UUID, ctx: Approver):
    """An explicit user action is the approval for this CRM write."""
    report = ctx.get(ResearchReport, report_id, "Research report")
    lead = ctx.optional(Lead, report.lead_id)
    if not lead:
        raise Invalid("Only research linked to a lead can be saved to the CRM")
    result = push_lead(ctx.db, ctx.workspace, lead, approved=True, note="Research approved and lead synced")
    report.crm_saved_at = datetime.now(UTC)
    audit(ctx.db, ctx.ws, ctx.user.id, "crm.research_approved", "research", report_id, mode=result["mode"])
    ctx.db.commit()
    return {"message": f"Approved. Lead {result['operation']} in {'HubSpot' if result['mode'] == 'live' else 'the demo CRM'}."}


# --- agent ---
@router.get("/agent/nodes", tags=["Research agent"])
def nodes(ctx: Context) -> list[dict[str, str]]:
    return [{"name": name, "label": label} for name, label, _ in NODES]


@router.post("/agent/run", status_code=202, response_model=ExecutionOut, tags=["Research agent"])
def run_agent(body: AgentIn, ctx: AI):
    execution = agent.start(ctx.db, ctx.get(Lead, body.lead_id), user_id=ctx.user.id, product=body.product)
    ctx.db.commit()
    ctx.db.refresh(execution)
    return execution


@router.post("/agent/{execution_id}/decision", status_code=202, response_model=Message, tags=["Research agent"])
def decide(execution_id: uuid.UUID, body: DecisionIn, ctx: Approver):
    execution = get_execution(ctx, execution_id)
    if execution.kind != "research_agent":
        raise Conflict("This execution does not use approvals")
    agent.decide(ctx.db, execution, approved=body.approved, note=body.note, by=ctx.user.full_name)
    audit(ctx.db, ctx.ws, ctx.user.id, "agent.approved" if body.approved else "agent.rejected", "execution", execution_id)
    ctx.db.commit()
    return {"message": "Approved. The agent is continuing." if body.approved else "Rejected. The agent is finishing."}


# --- outreach ---
@router.post("/outreach/generate", status_code=201, response_model=list[DraftOut], tags=["Outreach"])
def generate_outreach(body: OutreachIn, ctx: AI):
    lead = ctx.get(Lead, body.lead_id)
    drafts = ai.generate_outreach(ctx.db, ctx.workspace, lead, body.model_dump(exclude={"lead_id"}, exclude_none=True), user_id=ctx.user.id)
    ctx.db.commit()
    return drafts


@router.get("/outreach", response_model=Paged[DraftOut], tags=["Outreach"])
def list_outreach(ctx: Context, page: Paging, lead_id: uuid.UUID | None = None, status: str | None = None, draft_type: str | None = None):
    query = select(OutreachDraft).where(OutreachDraft.workspace_id == ctx.ws)
    for column, value in ((OutreachDraft.lead_id, lead_id), (OutreachDraft.status, status), (OutreachDraft.draft_type, draft_type)):
        if value:
            query = query.where(column == value)
    return page.paginate(ctx.db, query.order_by(OutreachDraft.created_at.desc(), OutreachDraft.variant))


@router.patch("/outreach/{draft_id}", response_model=DraftOut, tags=["Outreach"])
def update_draft(draft_id: uuid.UUID, body: DraftPatch, ctx: Annotated[Ctx, Depends(require("ai:use"))]):
    draft = ctx.get(OutreachDraft, draft_id, "Draft")
    data = {k: v for k, v in body.model_dump(exclude_unset=True).items() if v is not None}
    if data.get("status") in ("approved", "rejected"):
        require("ai:approve")(ctx)
        audit(ctx.db, ctx.ws, ctx.user.id, f"outreach.{data['status']}", "outreach_draft", draft_id)
        log_activity(ctx.db, ctx.ws, f"outreach_{data['status']}", f"Outreach draft {data['status']}", lead_id=draft.lead_id, user_id=ctx.user.id)
    elif {"subject", "body"} & set(data):
        data.setdefault("status", "draft")  # edited text needs a new approval
    for key, value in data.items():
        setattr(draft, key, value)
    ctx.db.commit()
    return draft


@router.delete("/outreach/{draft_id}", status_code=204, tags=["Outreach"])
def delete_draft(draft_id: uuid.UUID, ctx: Annotated[Ctx, Depends(require("ai:use"))]):
    ctx.db.delete(ctx.get(OutreachDraft, draft_id, "Draft"))
    ctx.db.commit()


# --- scoring ---
@router.get("/scoring/config", tags=["Lead scoring"])
def read_scoring(ctx: Context) -> dict[str, Any]:
    weights, icp = scoring_config(ctx.workspace)
    return {"weights": weights, "icp": icp, "labels": LABELS}


@router.put("/scoring/config", response_model=Message, tags=["Lead scoring"])
def save_scoring(body: ScoringConfig, ctx: Scoring):
    ctx.workspace.settings = ctx.workspace.settings | {"weights": body.weights, "icp": DEFAULT_ICP | body.icp}
    audit(ctx.db, ctx.ws, ctx.user.id, "scoring.configured", "workspace", ctx.ws, weights=body.weights)
    enqueue(ctx.db, "rescore_workspace", workspace_id=str(ctx.ws), trigger="weights_changed")
    ctx.db.commit()
    return {"message": "Saved. All leads are being rescored in the background."}


@router.post("/scoring/calculate", response_model=Message, tags=["Lead scoring"])
def calculate(body: ScoreIn, ctx: Annotated[Ctx, Depends(require("leads:write"))]):
    if body.all_leads:
        require("scoring:configure")(ctx)
        enqueue(ctx.db, "rescore_workspace", workspace_id=str(ctx.ws))
        ctx.db.commit()
        return {"message": "All leads are being rescored in the background"}
    if not body.lead_ids:
        raise Invalid("Provide lead_ids or set all_leads")
    results = score_leads(ctx.db, ctx.ws, body.lead_ids, "manual")
    ctx.db.commit()
    return {"message": f"{len(results)} lead(s) scored", "details": {str(lead.id): r.score for lead, r in results}}


@router.get("/scoring/{lead_id}", tags=["Lead scoring"])
def read_score(lead_id: uuid.UUID, ctx: Context) -> dict[str, Any]:
    ctx.get(Lead, lead_id)
    rows = ctx.db.scalars(select(LeadScore).where(LeadScore.workspace_id == ctx.ws, LeadScore.lead_id == lead_id)
                          .order_by(LeadScore.created_at.desc()).limit(20)).all()
    if not rows:
        raise NotFound("This lead has not been scored yet")
    return {"current": ScoreOut.model_validate(rows[0]),
            "history": [{"id": r.id, "score": r.score, "classification": r.classification, "trigger": r.trigger, "created_at": r.created_at} for r in rows]}


@router.post("/scoring/{lead_id}/explain", tags=["Lead scoring"])
def explain(lead_id: uuid.UUID, ctx: AI) -> dict[str, Any]:
    """AI wording for a score that was already calculated by fixed rules."""
    result = ai.explain_score(ctx.db, ctx.workspace, ctx.get(Lead, lead_id))
    ctx.db.commit()
    return result.data.model_dump() | {"provider": result.provider, "model": result.model}


# --- routing rules ---
@router.get("/routing/rules", response_model=list[RuleOut], tags=["Lead routing"])
def list_rules(ctx: Context):
    return ctx.db.scalars(select(RoutingRule).where(RoutingRule.workspace_id == ctx.ws).order_by(RoutingRule.priority, RoutingRule.created_at)).all()


def _rule_values(ctx: Ctx, body: RuleIn) -> dict[str, Any]:
    data = body.model_dump(mode="json")
    members = {str(i) for i in ctx.db.scalars(select(WorkspaceMember.user_id).where(WorkspaceMember.workspace_id == ctx.ws))}
    if set(data["assignee_ids"]) - members:
        raise Invalid("A selected representative is not a member of this workspace")
    return data


@router.post("/routing/rules", status_code=201, response_model=RuleOut, tags=["Lead routing"])
def create_rule(body: RuleIn, ctx: Routing):
    rule = RoutingRule(workspace_id=ctx.ws, **_rule_values(ctx, body))
    ctx.db.add(rule)
    ctx.db.commit()
    ctx.db.refresh(rule)
    return rule


@router.put("/routing/rules/{rule_id}", response_model=RuleOut, tags=["Lead routing"])
def update_rule(rule_id: uuid.UUID, body: RuleIn, ctx: Routing):
    rule = ctx.get(RoutingRule, rule_id, "Rule")
    for key, value in _rule_values(ctx, body).items():
        setattr(rule, key, value)
    ctx.db.commit()
    ctx.db.refresh(rule)
    return rule


@router.delete("/routing/rules/{rule_id}", status_code=204, tags=["Lead routing"])
def delete_rule(rule_id: uuid.UUID, ctx: Routing):
    ctx.db.delete(ctx.get(RoutingRule, rule_id, "Rule"))
    ctx.db.commit()
