"""AI use cases: provider choice, budget, caching, evidence checks and persistence."""

import hashlib
import json
import re
import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any, TypeVar

from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import BudgetExceeded, Invalid
from app.integrations.llm import DemoProvider, GeminiProvider, LLMProvider, LLMResult
from app.integrations.llm.base import Tool
from app.models import (
    Account,
    Activity,
    BuyingSignal,
    Lead,
    LeadScore,
    LLMUsage,
    Opportunity,
    OutreachDraft,
    ResearchReport,
    Workspace,
)
from app.schemas.ai import UNKNOWN, NextStep, OutreachData, ResearchData, ScoreExplanation
from app.services.audit import log_activity
from app.services.notifications import notify
from app.services.scoring import scoring_config
from app.utils.cache import cache_get, cache_set
from app.utils.normalize import normalize_domain

T = TypeVar("T", bound=BaseModel)


def is_live(workspace: Workspace) -> bool:
    """Live credentials belong to the deployment, so only one named workspace may use them."""
    s = get_settings()
    return s.app_mode == "live" and not workspace.is_demo and workspace.slug == s.live_workspace_slug


def get_provider(workspace: Workspace) -> LLMProvider:
    return GeminiProvider() if is_live(workspace) else DemoProvider()


def month_spend(db: Session) -> float:
    start = datetime.now(UTC).replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    return float(db.scalar(select(func.coalesce(func.sum(LLMUsage.cost_usd), 0)).where(
        LLMUsage.created_at >= start)) or 0)


def run_ai(db: Session, workspace: Workspace, operation: str, context: dict[str, Any], schema: type[T], *,
           grounded: bool = False, tools: list[Tool] | None = None, use_cache: bool = True) -> LLMResult[T]:
    provider = get_provider(workspace)
    raw = json.dumps([str(workspace.id), provider.name, provider.model, operation, context], sort_keys=True, default=str)
    key = f"ai:{hashlib.sha256(raw.encode()).hexdigest()}"
    if use_cache and (hit := cache_get(key)):
        return LLMResult(schema.model_validate(hit["data"]), hit["provider"], hit["model"], sources=hit["sources"])
    s = get_settings()
    if provider.name != "demo" and month_spend(db) >= s.gemini_monthly_budget_usd:
        raise BudgetExceeded("The monthly AI budget is used up. Raise GEMINI_MONTHLY_BUDGET_USD to continue.")
    result = provider.generate(operation, context, schema, grounded=grounded, tools=tools)
    if provider.name != "demo":
        cost = (result.input_tokens * s.gemini_input_price_per_mtok
                + result.output_tokens * s.gemini_output_price_per_mtok) / 1_000_000
        db.add(LLMUsage(workspace_id=workspace.id, provider=result.provider, model=result.model, operation=operation,
                        input_tokens=result.input_tokens, output_tokens=result.output_tokens, cost_usd=Decimal(str(cost))))
    cache_set(key, {"data": result.data.model_dump(), "provider": result.provider, "model": result.model,
                    "sources": result.sources}, s.ai_cache_ttl_seconds)
    return result


# --- research ---------------------------------------------------------------------------------

def separate_evidence(data: ResearchData, allowed_urls: set[str]) -> dict[str, Any]:
    """Keep a fact only if its source was really retrieved; demote the rest to hypotheses."""
    report = data.model_dump()
    keep: list[dict[str, Any]] = []
    demoted: list[dict[str, Any]] = []
    for fact in report["verified_facts"]:
        (keep if fact["source"] == "workspace" or fact["source"] in allowed_urls else demoted).append(fact)
    report["verified_facts"] = keep
    report["unverified_claims"] = [f["statement"] for f in demoted]
    report["buying_signals"] = [s for s in report["buying_signals"]
                                if s["source"] == "workspace" or s["source"] in allowed_urls]
    # Figures need at least one web source; otherwise they are reported as Unknown.
    if not any(f["source"] in allowed_urls for f in keep):
        for name in ("employee_count", "annual_revenue", "recent_funding"):
            report[name] = UNKNOWN
    return report


def evidence_quality(report: dict[str, Any]) -> str:
    web = sum(f["source"] != "workspace" for f in report["verified_facts"])
    return "high" if web >= 4 else "medium" if web >= 1 or len(report["verified_facts"]) >= 3 else "low"


def _signal_facts(db: Session, account_id: uuid.UUID | None) -> list[dict[str, Any]]:
    if not account_id:
        return []
    return [{"signal_type": s.signal_type, "description": s.description, "confidence": s.confidence,
             "date": f"{s.occurred_at:%Y-%m-%d}"} for s in db.scalars(
        select(BuyingSignal).where(BuyingSignal.account_id == account_id,
                                   BuyingSignal.occurred_at >= datetime.now(UTC) - timedelta(days=120))
        .order_by(BuyingSignal.occurred_at.desc()).limit(8))]


def research_company(db: Session, workspace: Workspace, inputs: dict[str, Any], *, user_id: uuid.UUID | None,
                     lead: Lead | None = None, account: Account | None = None, force: bool = False) -> ResearchReport:
    account = account or (lead.account if lead else None)
    if account is None and (domain := normalize_domain(inputs.get("website"))):
        account = db.scalar(select(Account).where(Account.workspace_id == workspace.id, Account.domain == domain))
    _, icp = scoring_config(workspace)
    context = {k: v for k, v in inputs.items() if v}
    context.setdefault("product", icp["product_description"])
    context["target_industry"] = context.get("industry") in icp["target_industries"]
    if account:
        context["account"] = {"company_size": account.company_size, "country": account.country,
                              "industry": account.industry}
        context.setdefault("industry", account.industry)
        context["target_industry"] = context["industry"] in icp["target_industries"]
        context["signals"] = _signal_facts(db, account.id)
    account_id = account.id if account else None
    tools = [Tool("get_recent_activities", "Titles of the latest recorded activities with this account.",
                  lambda: [a.title for a in db.scalars(select(Activity).where(Activity.account_id == account_id)
                           .order_by(Activity.occurred_at.desc()).limit(15))] if account_id else []),
             Tool("get_buying_signals", "Buying signals recorded for this account in the last 120 days.",
                  lambda: _signal_facts(db, account_id))]
    result = run_ai(db, workspace, "research", context, ResearchData, grounded=True, tools=tools, use_cache=not force)
    report = separate_evidence(result.data, {s["url"] for s in result.sources})
    report["sources"] = [*result.sources, {"title": "Workspace CRM data", "url": "workspace"}]
    report["generated_at"] = datetime.now(UTC).isoformat()
    row = ResearchReport(workspace_id=workspace.id, account_id=account_id, lead_id=lead.id if lead else None,
                         created_by_id=user_id, company_name=inputs["company_name"], provider=result.provider,
                         model=result.model, input=inputs, report=report, evidence_quality=evidence_quality(report),
                         input_tokens=result.input_tokens, output_tokens=result.output_tokens)
    db.add(row)
    db.flush()
    log_activity(db, workspace.id, "research", f"Research report created for {row.company_name}",
                 lead_id=row.lead_id, account_id=account_id, user_id=user_id)
    notify(db, workspace.id, "research_completed", f"Research ready: {row.company_name}", user_id=user_id,
           link=f"/research?report={row.id}", dedupe_key=f"research:{row.id}")
    return row


def lead_research_inputs(lead: Lead, product: str | None = None) -> dict[str, Any]:
    return {"company_name": lead.company_name, "website": lead.website, "industry": lead.industry,
            "contact_name": lead.full_name, "contact_title": lead.job_title, "product": product}


# --- outreach ---------------------------------------------------------------------------------

_NUMBER = re.compile(r"(?<![\w.])[$€£₹]?\d[\d,.]*\s?(?:%|percent|x\b|million|billion|k\b)?(?![\d,.]*[ -]minute)", re.I)
_CLAIMS = ("guarantee", "proven to", "our customers saw", "as we discussed", "as discussed", "great speaking with you",
           "mutual friend", "#1", "best-in-class", "industry-leading")


def check_outreach(body: str, context: dict[str, Any]) -> list[str]:
    """Deterministic guard against invented personalisation and unsupported claims."""
    warnings = []
    known = json.dumps(context, default=str).lower()
    for number in {m.group().strip(" .,") for m in _NUMBER.finditer(re.sub(r"(?m)^\d+\.\s", "", body))}:
        if number.lower() not in known and number not in {"1", "2", "3"}:
            warnings.append(f"Number not found in the source data: {number}")
    if re.search(r"\[[^\]]+\]|\{\{?[^}]+\}", body):
        warnings.append("Contains an unfilled placeholder")
    warnings += [f"Unsupported claim: \"{c}\"" for c in _CLAIMS if c in body.lower()]
    if len(body.split()) < 12:
        warnings.append("The text is too short")
    return warnings


def generate_outreach(db: Session, workspace: Workspace, lead: Lead, params: dict[str, Any], *,
                      user_id: uuid.UUID | None, research: ResearchReport | None = None,
                      use_cache: bool = True) -> list[OutreachDraft]:
    research = research or db.scalar(select(ResearchReport).where(
        ResearchReport.workspace_id == workspace.id, ResearchReport.lead_id == lead.id)
        .order_by(ResearchReport.created_at.desc()).limit(1))
    _, icp = scoring_config(workspace)
    context = {"first_name": lead.first_name, "job_title": lead.job_title, "company_name": lead.company_name,
               "industry": lead.industry, "signals": _signal_facts(db, lead.account_id),
               "draft_type": "cold_email", "tone": "professional", "length": "medium", "variations": 2}
    context |= {k: v for k, v in params.items() if v}
    context.setdefault("product", icp["product_name"])
    if research:
        context["pain_points"] = research.report.get("pain_points", [])
        context["verified_facts"] = research.report.get("verified_facts", [])
    result = run_ai(db, workspace, "outreach", context, OutreachData, use_cache=use_cache)
    drafts = [OutreachDraft(
        workspace_id=workspace.id, lead_id=lead.id, research_id=research.id if research else None,
        created_by_id=user_id, draft_type=context["draft_type"], tone=context["tone"], variant=i,
        subject=v.subject, body=v.body, provider=result.provider, model=result.model, params=params,
        warnings=check_outreach(f"{v.subject}\n{v.body}", context))
        for i, v in enumerate(result.data.variations, start=1)]
    db.add_all(drafts)
    db.flush()
    log_activity(db, workspace.id, "outreach_draft", f"{len(drafts)} {str(context['draft_type']).replace('_', ' ')} draft(s) created",
                 lead_id=lead.id, account_id=lead.account_id, user_id=user_id)
    return drafts


def explain_score(db: Session, workspace: Workspace, lead: Lead) -> LLMResult[ScoreExplanation]:
    score = db.scalar(select(LeadScore).where(LeadScore.workspace_id == workspace.id, LeadScore.lead_id == lead.id)
                      .order_by(LeadScore.created_at.desc()).limit(1))
    if not score:
        raise Invalid("Calculate the score first")
    return run_ai(db, workspace, "score_explanation", {
        "name": lead.full_name, "score": score.score, "classification": score.classification,
        "factors": score.breakdown, "missing": score.missing, "recommendation": score.recommendation}, ScoreExplanation)


def recommend_next_step(db: Session, workspace: Workspace, opp: Opportunity) -> LLMResult[NextStep]:
    idle = (datetime.now(UTC) - opp.last_activity_at).days if opp.last_activity_at else None
    return run_ai(db, workspace, "next_step", {
        "opportunity": opp.name, "company": opp.account.name, "stage": opp.stage, "amount": str(opp.amount),
        "currency": opp.currency, "expected_close_date": opp.expected_close_date, "days_since_activity": idle,
        "signals": _signal_facts(db, opp.account_id)}, NextStep)
