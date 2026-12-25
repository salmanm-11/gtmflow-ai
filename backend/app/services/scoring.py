"""Deterministic, explainable lead scoring. No model output ever changes the number."""

import uuid
from collections import defaultdict
from dataclasses import asdict, dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import func, insert, select
from sqlalchemy.orm import Session

from app.models import Activity, BuyingSignal, Lead, LeadScore, Workspace
from app.services.events import emit

DEFAULT_WEIGHTS = {
    "industry_fit": 20, "company_size_fit": 15, "authority": 15, "intent_signals": 20,
    "engagement": 10, "data_completeness": 10, "product_relevance": 10,
}
LABELS = {
    "industry_fit": "Industry fit", "company_size_fit": "Company size fit",
    "authority": "Decision-making authority", "intent_signals": "Buying intent signals",
    "engagement": "Engagement history", "data_completeness": "Data completeness",
    "product_relevance": "Product relevance",
}
DEFAULT_ICP: dict[str, Any] = {
    "product_name": "GTMFlow AI",
    "product_description": "Sales automation and CRM data quality platform for revenue teams",
    "target_industries": ["SaaS", "Fintech", "Cybersecurity"],
    "adjacent_industries": ["Healthcare", "E-commerce", "Professional Services"],
    "target_sizes": ["51-200", "201-500", "501-1000"],
    "adjacent_sizes": ["11-50", "1001-5000"],
    "relevant_functions": ["sales", "revenue", "growth", "marketing", "operations", "gtm", "revops"],
}
ENGAGEMENT_TYPES = ("email_reply", "meeting", "call", "website_visit", "content_download", "form_submission")
_SENIORITY = (
    (1.0, ("chief", "ceo", "cro", "cmo", "coo", "cto", "cfo", "founder", "president", "owner")),
    (0.9, ("vp", "vice president", "svp", "evp")),
    (0.8, ("director", "head of", "head,")),
    (0.5, ("manager", "lead", "principal")),
)
_SIGNAL_WEIGHT = {
    "demo_request": 1.0, "form_submission": 0.7, "funding": 0.7, "repeated_engagement": 0.6,
    "expansion": 0.5, "leadership_change": 0.5, "hiring": 0.4, "product_launch": 0.4,
    "content_download": 0.4, "crm_change": 0.2,
}
_CONFIDENCE = {"high": 1.0, "medium": 0.7, "low": 0.4}
_COMPLETENESS = ("job_title", "phone", "website", "industry", "company_size", "location", "annual_revenue_range")


@dataclass
class Factor:
    key: str
    label: str
    points: int
    max_points: int
    reason: str


@dataclass
class ScoreResult:
    score: int
    classification: str
    factors: list[Factor]
    missing: list[str]
    recommendation: str
    priority: str


def classify(score: int) -> str:
    return "Hot" if score >= 80 else "Warm" if score >= 60 else "Nurture" if score >= 40 else "Low Priority"


def _authority(title: str | None) -> tuple[float, str]:
    if not title:
        return 0.0, "Job title is missing"
    words = f" {title.lower().replace('-', ' ').replace(',', ' ')} "
    for ratio, terms in _SENIORITY:
        if any(f" {t} " in words or (" " in t and t in words) for t in terms):
            return ratio, f"{title} is a {'senior decision maker' if ratio >= 0.8 else 'likely influencer'}"
    return 0.25, f"{title} is probably not a budget holder"


def score_lead(lead: Any, signals: list[Any], engagement: int, weights: dict[str, int],
               icp: dict[str, Any], now: datetime | None = None) -> ScoreResult:
    """Pure function: the same inputs always give the same score."""
    now = now or datetime.now(UTC)
    parts: dict[str, tuple[float, str]] = {}
    missing = [f for f in _COMPLETENESS if not getattr(lead, f)]

    industry = lead.industry
    if not industry:
        parts["industry_fit"] = 0.0, "Industry is unknown"
    elif industry in icp["target_industries"]:
        parts["industry_fit"] = 1.0, f"{industry} is a target industry"
    elif industry in icp["adjacent_industries"]:
        parts["industry_fit"] = 0.5, f"{industry} is an adjacent industry"
    else:
        parts["industry_fit"] = 0.1, f"{industry} is outside the ideal customer profile"

    size = lead.company_size
    if not size:
        parts["company_size_fit"] = 0.0, "Company size is unknown"
    elif size in icp["target_sizes"]:
        parts["company_size_fit"] = 1.0, f"{size} employees matches the target size"
    elif size in icp["adjacent_sizes"]:
        parts["company_size_fit"] = 0.5, f"{size} employees is close to the target size"
    else:
        parts["company_size_fit"] = 0.15, f"{size} employees is outside the target size"

    parts["authority"] = _authority(lead.job_title)

    strength, names = 0.0, []
    for signal in signals:
        age = max(0, (now - signal.occurred_at).days)
        if age <= 90:
            decay = 1.0 if age <= 30 else 0.6
            strength += _SIGNAL_WEIGHT.get(signal.signal_type, 0.3) * _CONFIDENCE.get(signal.confidence, 0.5) * decay
            names.append(signal.signal_type.replace("_", " "))
    unique = list(dict.fromkeys(names))
    parts["intent_signals"] = (min(1.0, strength), f"Recent signals: {', '.join(unique[:4])}" if unique
                               else "No buying signals in the last 90 days")
    parts["engagement"] = (min(1.0, engagement / 5), f"{engagement} engagement events in the last 60 days"
                           if engagement else "No recent engagement")
    complete = 1 - len(missing) / len(_COMPLETENESS)
    parts["data_completeness"] = complete, (f"Missing: {', '.join(m.replace('_', ' ') for m in missing)}"
                                            if missing else "All key fields are present")
    title = (lead.job_title or "").lower()
    match = next((f for f in icp["relevant_functions"] if f.lower() in title), None)
    fit = 0.6 * bool(match) + 0.4 * parts["industry_fit"][0]
    parts["product_relevance"] = fit, (f"Role relates to {match}, which uses {icp['product_name']}" if match
                                       else "Role is not directly linked to the product")

    factors = [Factor(k, LABELS[k], round(max(0.0, min(1.0, parts[k][0])) * weights[k]), weights[k], parts[k][1])
               for k in DEFAULT_WEIGHTS]
    total = max(0, min(100, sum(f.points for f in factors)))
    label = classify(total)
    return ScoreResult(total, label, factors, missing, *_recommend(label, unique, missing, engagement))


def _recommend(label: str, signals: list[str], missing: list[str], engagement: int) -> tuple[str, str]:
    if "demo request" in signals:
        return "Reply to the demo request and schedule a discovery call today", "P1 - today"
    if label == "Hot":
        return "Call within 24 hours and propose a discovery call", "P1 - today"
    if label == "Warm":
        return ("Send a personalised email this week" if not engagement
                else "Follow up on the recent engagement this week"), "P2 - this week"
    if len(missing) >= 3:
        return f"Enrich the record first: {', '.join(m.replace('_', ' ') for m in missing[:3])}", "P3 - enrich"
    if label == "Nurture":
        return "Add to a nurture sequence and watch for buying signals", "P3 - nurture"
    return "Do not prioritise; review again if a buying signal arrives", "P4 - monitor"


def scoring_config(workspace: Workspace) -> tuple[dict[str, int], dict[str, Any]]:
    settings = workspace.settings or {}
    return DEFAULT_WEIGHTS | settings.get("weights", {}), DEFAULT_ICP | settings.get("icp", {})


def score_leads(db: Session, workspace_id: uuid.UUID, lead_ids: list[uuid.UUID], trigger: str,
                *, depth: int = 0, emit_events: bool = True) -> list[tuple[Lead, ScoreResult]]:
    """Score in one batch: three reads and two writes, independent of batch size."""
    workspace = db.get_one(Workspace, workspace_id)
    weights, icp = scoring_config(workspace)
    leads = list(db.scalars(select(Lead).where(Lead.workspace_id == workspace_id, Lead.id.in_(lead_ids))))
    if not leads:
        return []
    now = datetime.now(UTC)
    by_account: dict[uuid.UUID, list[BuyingSignal]] = defaultdict(list)
    accounts = {lead.account_id for lead in leads if lead.account_id}
    for signal in db.scalars(select(BuyingSignal).where(
            BuyingSignal.workspace_id == workspace_id, BuyingSignal.account_id.in_(accounts),
            BuyingSignal.occurred_at >= now - timedelta(days=90)).order_by(BuyingSignal.occurred_at.desc())):
        by_account[signal.account_id].append(signal)
    engagement: dict[uuid.UUID, int] = {row[0]: row[1] for row in db.execute(  # type: ignore[misc]
        select(Activity.lead_id, func.count()).where(
            Activity.workspace_id == workspace_id, Activity.lead_id.in_([lead.id for lead in leads]),
            Activity.type.in_(ENGAGEMENT_TYPES), Activity.occurred_at >= now - timedelta(days=60),
        ).group_by(Activity.lead_id))}

    results, history = [], []
    for lead in leads:
        signals = [s for s in by_account.get(lead.account_id, []) if s.lead_id in (None, lead.id)] \
            if lead.account_id else []
        result = score_lead(lead, signals, engagement.get(lead.id, 0), weights, icp, now)
        previous = lead.classification
        changed = lead.score != result.score
        history.append({"workspace_id": workspace_id, "lead_id": lead.id, "score": result.score,
                        "classification": result.classification, "missing": result.missing, "trigger": trigger,
                        "breakdown": [asdict(f) for f in result.factors],
                        "recommendation": f"{result.recommendation} ({result.priority})"})
        lead.score, lead.classification = result.score, result.classification
        results.append((lead, result, previous, changed))
    db.execute(insert(LeadScore), history)
    db.flush()
    if emit_events:
        for lead, result, previous, changed in results:
            if changed:
                emit(db, workspace_id, "lead_score_updated", lead=lead, depth=depth,
                     key=f"score:{lead.id}:{result.score}:{now:%Y%m%d%H}")
            if result.classification == "Hot" and previous != "Hot":
                emit(db, workspace_id, "high_priority_lead", lead=lead, depth=depth,
                     key=f"hot:{lead.id}:{now:%Y%m%d}")
    return [(lead, result) for lead, result, *_ in results]
