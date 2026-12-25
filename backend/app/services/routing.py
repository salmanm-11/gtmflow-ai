"""Rule-based lead assignment with a human-readable reason for every decision."""

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.errors import Invalid
from app.models import Account, AssignmentHistory, Lead, RoutingRule, WorkspaceMember
from app.services.audit import log_activity
from app.services.notifications import notify
from app.workflows.conditions import lead_facts, matches

STRATEGIES = ("account_owner", "territory", "industry", "least_loaded", "round_robin")
_NEVER = datetime.min.replace(tzinfo=UTC)
DEFAULT_RULES = [
    {"name": "Existing account owner", "priority": 10, "conditions": [], "strategy": "account_owner"},
    {"name": "Territory match", "priority": 20, "conditions": [], "strategy": "territory"},
    {"name": "Industry specialist", "priority": 30, "conditions": [], "strategy": "industry"},
    {"name": "Round robin fallback", "priority": 100, "conditions": [], "strategy": "round_robin"},
]


@dataclass
class Rep:
    user_id: uuid.UUID
    name: str
    territories: list[str]
    industries: list[str]
    capacity: int
    available: bool
    workload: int
    last_assigned_at: datetime | None

    @property
    def load(self) -> float:
        return self.workload / max(1, self.capacity)


@dataclass
class Decision:
    rep: Rep
    rule: str
    reason: str


def choose_rep(lead: Any, owner_id: uuid.UUID | None, reps: list[Rep],
               rules: list[dict[str, Any]]) -> Decision | None:
    """Pure decision function: first matching rule that yields a free representative wins."""
    free = [r for r in reps if r.available and r.workload < r.capacity]
    for rule in rules:
        if not matches(rule["conditions"], lead_facts(lead)):
            continue
        allowed = {str(a) for a in rule.get("assignee_ids") or []}
        pool = [r for r in free if not allowed or str(r.user_id) in allowed]
        strategy = rule["strategy"]
        if strategy == "account_owner":
            pool, why = [r for r in pool if r.user_id == owner_id], "already owns this account"
        elif strategy == "territory":
            pool, why = [r for r in pool if lead.location and lead.location in r.territories], f"covers {lead.location}"
        elif strategy == "industry":
            pool, why = [r for r in pool if lead.industry and lead.industry in r.industries], f"specialises in {lead.industry}"
        elif strategy == "round_robin":
            why = "is next in the round-robin order"
        else:
            why = "has the lowest workload"
        if not pool:
            continue
        by_load = strategy != "round_robin"
        rep = min(pool, key=lambda r: (r.load if by_load else 0, r.last_assigned_at or _NEVER, r.name))
        return Decision(rep, rule["name"], f"{rep.name} {why} ({rep.workload}/{rep.capacity} open leads)")
    return None


def load_reps(db: Session, workspace_id: uuid.UUID) -> list[Rep]:
    counts: dict[uuid.UUID | None, int] = {row[0]: row[1] for row in db.execute(
        select(Lead.assigned_to_id, func.count()).where(
            Lead.workspace_id == workspace_id, Lead.assigned_to_id.is_not(None),
            Lead.status.not_in(("converted", "disqualified"))).group_by(Lead.assigned_to_id))}
    members = db.scalars(select(WorkspaceMember).where(
        WorkspaceMember.workspace_id == workspace_id, WorkspaceMember.receives_leads.is_(True)))
    return [Rep(m.user_id, m.user.full_name, m.territories, m.industries, m.capacity,
                m.is_available and m.user.is_active, counts.get(m.user_id, 0), m.last_assigned_at)
            for m in members]


def route_leads(db: Session, workspace_id: uuid.UUID, leads: list[Lead], *, notify_reps: bool = True) -> int:
    """Assign unowned leads. Workload is tracked in memory so one batch spreads evenly."""
    todo = [lead for lead in leads if lead.assigned_to_id is None]
    if not todo:
        return 0
    # Serialise routing per workspace so concurrent workers do not pick the same rep.
    db.execute(select(func.pg_advisory_xact_lock(func.hashtext(f"route:{workspace_id}"))))
    reps = load_reps(db, workspace_id)
    rules = [{"name": r.name, "conditions": r.conditions, "strategy": r.strategy, "assignee_ids": r.assignee_ids}
             for r in db.scalars(select(RoutingRule).where(
                 RoutingRule.workspace_id == workspace_id, RoutingRule.enabled.is_(True))
                 .order_by(RoutingRule.priority))]
    owners: dict[uuid.UUID, uuid.UUID | None] = {row[0]: row[1] for row in db.execute(
        select(Account.id, Account.owner_id).where(
            Account.workspace_id == workspace_id, Account.id.in_({x.account_id for x in todo})))}
    assigned = 0
    for lead in todo:
        owner = owners.get(lead.account_id) if lead.account_id else None
        decision = choose_rep(lead, owner, reps, rules)
        if not decision:
            continue
        decision.rep.workload += 1
        decision.rep.last_assigned_at = datetime.now(UTC)
        _assign(db, lead, decision.rep.user_id, decision.rule, decision.reason, notify_reps)
        assigned += 1
    for member in db.scalars(select(WorkspaceMember).where(WorkspaceMember.workspace_id == workspace_id)):
        rep = next((r for r in reps if r.user_id == member.user_id), None)
        if rep and rep.last_assigned_at:
            member.last_assigned_at = rep.last_assigned_at
    return assigned


def reassign(db: Session, lead: Lead, user_id: uuid.UUID | None, actor_id: uuid.UUID, actor: str) -> None:
    if user_id and not db.scalar(select(WorkspaceMember.id).where(
            WorkspaceMember.workspace_id == lead.workspace_id, WorkspaceMember.user_id == user_id)):
        raise Invalid("The representative is not a member of this workspace")
    if lead.assigned_to_id != user_id:
        _assign(db, lead, user_id, "Manual assignment", f"Changed by {actor}", True, actor_id)


def _assign(db: Session, lead: Lead, user_id: uuid.UUID | None, rule: str, reason: str,
            alert: bool, actor_id: uuid.UUID | None = None) -> None:
    db.add(AssignmentHistory(workspace_id=lead.workspace_id, lead_id=lead.id, from_user_id=lead.assigned_to_id,
                             to_user_id=user_id, rule_name=rule, reason=reason))
    lead.assigned_to_id = user_id
    db.flush()
    db.expire(lead, ["assigned_to"])  # reload the owner with the new key
    log_activity(db, lead.workspace_id, "assignment", "Lead assigned" if user_id else "Lead unassigned",
                 lead_id=lead.id, account_id=lead.account_id, user_id=actor_id, description=f"{rule}: {reason}")
    if alert and user_id:
        notify(db, lead.workspace_id, "lead_assigned", f"New lead assigned: {lead.full_name}",
               body=f"{lead.company_name} - {reason}", user_id=user_id, link=f"/leads/{lead.id}",
               dedupe_key=f"assign:{lead.id}:{user_id}:{datetime.now(UTC):%Y%m%d}")
