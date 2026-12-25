"""Accounts, contacts, opportunities, signals and global search."""

import uuid
from datetime import UTC, datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, or_, select

from app.api.deps import Context, Ctx, Paging, ai_limited, require
from app.core.constants import STAGE_PROBABILITY
from app.core.errors import Conflict, Invalid
from app.models import (
    Account,
    Activity,
    BuyingCommittee,
    BuyingCommitteeMember,
    BuyingSignal,
    Contact,
    Lead,
    Opportunity,
    OpportunityStageHistory,
    ResearchReport,
    WorkspaceMember,
)
from app.repositories.leads import like
from app.schemas.common import Paged
from app.schemas.crm import (
    AccountIn,
    AccountOut,
    AccountPatch,
    ActivityOut,
    CommitteeMemberIn,
    ContactIn,
    ContactOut,
    ContactPatch,
    LeadOut,
    OpportunityIn,
    OpportunityOut,
    OpportunityPatch,
    SignalIn,
    SignalOut,
)
from app.schemas.ops import ReportSummary
from app.services.ai import recommend_next_step
from app.services.audit import audit, log_activity
from app.services.signals import add_signal
from app.utils import normalize as n

router = APIRouter()
Writer = Annotated[Ctx, Depends(require("leads:write"))]
Deals = Annotated[Ctx, Depends(require("deals:write"))]
Search = Annotated[str | None, Query(max_length=100)]
Order = Literal["asc", "desc"]


def _order(column: Any, order: Order, tiebreak: Any) -> tuple[Any, Any]:
    return (column.asc() if order == "asc" else column.desc()).nulls_last(), tiebreak


def _check_member(ctx: Ctx, user_id: uuid.UUID | None) -> None:
    if user_id and not ctx.db.scalar(select(WorkspaceMember.id).where(WorkspaceMember.workspace_id == ctx.ws, WorkspaceMember.user_id == user_id)):
        raise Invalid("The owner is not a member of this workspace")


# --- accounts ---
@router.get("/accounts", response_model=Paged[AccountOut], tags=["Accounts"])
def list_accounts(ctx: Context, page: Paging, q: Search = None, industry: str | None = None, country: str | None = None, company_size: str | None = None,
                  sort: Literal["name", "created_at", "industry", "country"] = "name", order: Order = "asc"):
    query = select(Account).where(Account.workspace_id == ctx.ws)
    if q:
        query = query.where(or_(Account.name.ilike(like(q)), Account.domain.ilike(like(q))))
    for column, value in ((Account.industry, industry), (Account.country, country), (Account.company_size, company_size)):
        if value:
            query = query.where(column == value)
    return page.paginate(ctx.db, query.order_by(*_order(getattr(Account, sort), order, Account.id)))


def _account_values(ctx: Ctx, data: dict[str, Any], current: Account | None = None) -> dict[str, Any]:
    if data.get("domain"):
        data["domain"] = n.normalize_domain(data["domain"])
        if not data["domain"]:
            raise Invalid("Website domain is not valid")
    if "name" in data:
        if not data["name"]:
            raise Invalid("Name is required")
        data["normalized_name"] = n.company_key(data["name"]) or data["name"].lower()
    data = {k: (v or None) for k, v in data.items()}
    for key, fn in (("industry", n.normalize_industry), ("country", n.normalize_country)):
        if data.get(key):
            data[key] = fn(data[key])
    _check_member(ctx, data.get("owner_id"))
    if data.get("domain"):
        clash = ctx.db.scalar(select(Account).where(Account.workspace_id == ctx.ws, Account.domain == data["domain"]))
        if clash and (current is None or clash.id != current.id):
            raise Conflict(f"{clash.name} already uses this domain", code="duplicate_account")
    return data


@router.post("/accounts", status_code=201, response_model=AccountOut, tags=["Accounts"])
def create_account(body: AccountIn, ctx: Writer):
    values = _account_values(ctx, body.model_dump())
    if not values["domain"] and ctx.db.scalar(select(Account.id).where(
            Account.workspace_id == ctx.ws, Account.normalized_name == values["normalized_name"]).limit(1)):
        raise Conflict("An account with this name already exists. Add a website domain to tell them apart.", code="duplicate_account")
    account = Account(workspace_id=ctx.ws, **values)
    ctx.db.add(account)
    ctx.db.commit()
    ctx.db.refresh(account)
    return account


@router.get("/accounts/{account_id}", tags=["Accounts"])
def read_account(account_id: uuid.UUID, ctx: Context) -> dict[str, Any]:
    """The account with everything linked to it."""
    account = ctx.get(Account, account_id)

    def linked(model: Any, order: Any, schema: Any, limit: int = 50) -> list[Any]:
        return [schema.model_validate(r) for r in ctx.db.scalars(
            select(model).where(model.workspace_id == ctx.ws, model.account_id == account_id).order_by(order).limit(limit))]

    committee = ctx.db.scalar(select(BuyingCommittee).where(BuyingCommittee.account_id == account_id))
    return {"account": AccountOut.model_validate(account), "leads": linked(Lead, Lead.score.desc().nulls_last(), LeadOut),
            "contacts": linked(Contact, Contact.first_name, ContactOut), "opportunities": linked(Opportunity, Opportunity.created_at.desc(), OpportunityOut),
            "signals": linked(BuyingSignal, BuyingSignal.occurred_at.desc(), SignalOut), "activities": linked(Activity, Activity.occurred_at.desc(), ActivityOut, 30),
            "research": linked(ResearchReport, ResearchReport.created_at.desc(), ReportSummary, 10),
            "committee": [{"id": m.id, "role": m.role, "contact": ContactOut.model_validate(m.contact)} for m in committee.members] if committee else []}


@router.patch("/accounts/{account_id}", response_model=AccountOut, tags=["Accounts"])
def update_account(account_id: uuid.UUID, body: AccountPatch, ctx: Writer):
    account = ctx.get(Account, account_id)
    for key, value in _account_values(ctx, body.model_dump(exclude_unset=True), account).items():
        setattr(account, key, value)
    ctx.db.commit()
    ctx.db.refresh(account)
    return account


@router.delete("/accounts/{account_id}", status_code=204, tags=["Accounts"])
def delete_account(account_id: uuid.UUID, ctx: Annotated[Ctx, Depends(require("leads:delete"))]):
    ctx.db.delete(ctx.get(Account, account_id))
    audit(ctx.db, ctx.ws, ctx.user.id, "account.deleted", "account", account_id)
    ctx.db.commit()


@router.post("/accounts/{account_id}/committee", status_code=201, tags=["Accounts"])
def add_to_committee(account_id: uuid.UUID, body: CommitteeMemberIn, ctx: Writer) -> dict[str, Any]:
    ctx.get(Account, account_id)
    contact = ctx.get(Contact, body.contact_id)
    if contact.account_id != account_id:
        raise Invalid("The contact belongs to another account")
    committee = ctx.db.scalar(select(BuyingCommittee).where(BuyingCommittee.account_id == account_id))
    if committee is None:
        committee = BuyingCommittee(id=uuid.uuid4(), workspace_id=ctx.ws, account_id=account_id)
        ctx.db.add(committee)
        ctx.db.flush()
    member = next((m for m in committee.members if m.contact_id == contact.id), None)
    if member is None:
        member = BuyingCommitteeMember(id=uuid.uuid4(), workspace_id=ctx.ws, committee_id=committee.id, contact_id=contact.id, role=body.role)
        ctx.db.add(member)
    member.role = body.role
    ctx.db.commit()
    return {"id": member.id, "role": member.role}


@router.delete("/committee-members/{member_id}", status_code=204, tags=["Accounts"])
def remove_from_committee(member_id: uuid.UUID, ctx: Writer):
    ctx.db.delete(ctx.get(BuyingCommitteeMember, member_id, "Committee member"))
    ctx.db.commit()


# --- contacts ---
@router.get("/contacts", response_model=Paged[ContactOut], tags=["Contacts"])
def list_contacts(ctx: Context, page: Paging, q: Search = None, account_id: uuid.UUID | None = None,
                  sort: Literal["first_name", "created_at", "job_title", "email"] = "first_name", order: Order = "asc"):
    query = select(Contact).where(Contact.workspace_id == ctx.ws)
    if account_id:
        query = query.where(Contact.account_id == account_id)
    for word in (q or "").split()[:5]:
        term = like(word)
        query = query.where(or_(Contact.first_name.ilike(term), Contact.last_name.ilike(term), Contact.email.ilike(term), Contact.job_title.ilike(term)))
    return page.paginate(ctx.db, query.order_by(*_order(getattr(Contact, sort), order, Contact.id)))


def _contact_values(ctx: Ctx, data: dict[str, Any], current_id: uuid.UUID | None = None) -> dict[str, Any]:
    ctx.optional(Account, data.get("account_id"))
    if "first_name" in data and not data["first_name"]:
        raise Invalid("First name is required")
    if "email" in data:
        data["email"] = n.normalize_email(data["email"])
        if not data["email"]:
            raise Invalid("Email is not valid")
        clash = ctx.db.scalar(select(Contact.id).where(Contact.workspace_id == ctx.ws, Contact.email == data["email"]))
        if clash and clash != current_id:
            raise Conflict("A contact with this email already exists", code="duplicate_contact")
    if data.get("phone"):
        data["phone"] = n.normalize_phone(data["phone"])
        if not data["phone"]:
            raise Invalid("Phone number is not valid")
    if "last_name" in data:
        data["last_name"] = data["last_name"] or ""
    return data


@router.post("/contacts", status_code=201, response_model=ContactOut, tags=["Contacts"])
def create_contact(body: ContactIn, ctx: Writer):
    contact = Contact(workspace_id=ctx.ws, **_contact_values(ctx, body.model_dump()))
    ctx.db.add(contact)
    ctx.db.commit()
    ctx.db.refresh(contact)
    return contact


@router.patch("/contacts/{contact_id}", response_model=ContactOut, tags=["Contacts"])
def update_contact(contact_id: uuid.UUID, body: ContactPatch, ctx: Writer):
    contact = ctx.get(Contact, contact_id)
    for key, value in _contact_values(ctx, body.model_dump(exclude_unset=True), contact_id).items():
        setattr(contact, key, value)
    ctx.db.commit()
    ctx.db.refresh(contact)
    return contact


@router.delete("/contacts/{contact_id}", status_code=204, tags=["Contacts"])
def delete_contact(contact_id: uuid.UUID, ctx: Annotated[Ctx, Depends(require("leads:delete"))]):
    ctx.db.delete(ctx.get(Contact, contact_id))
    audit(ctx.db, ctx.ws, ctx.user.id, "contact.deleted", "contact", contact_id)
    ctx.db.commit()


# --- opportunities ---
@router.get("/opportunities", response_model=list[OpportunityOut], tags=["Sales pipeline"])
def list_opportunities(ctx: Context, q: Search = None, owner_id: uuid.UUID | None = None, stage: str | None = None,
                       currency: str | None = None, min_amount: Annotated[float | None, Query(ge=0)] = None):
    query = select(Opportunity).join(Account).where(Opportunity.workspace_id == ctx.ws)
    if q:
        query = query.where(or_(Opportunity.name.ilike(like(q)), Account.name.ilike(like(q))))
    for column, value in ((Opportunity.owner_id, owner_id), (Opportunity.stage, stage), (Opportunity.currency, currency)):
        if value:
            query = query.where(column == value)
    if min_amount is not None:
        query = query.where(Opportunity.amount >= min_amount)
    return ctx.db.scalars(query.order_by(Opportunity.updated_at.desc()).limit(1000)).all()


def _move(ctx: Ctx, opp: Opportunity, stage: str, before: str | None) -> None:
    opp.stage = stage
    opp.closed_at = datetime.now(UTC) if stage.startswith("closed_") else None
    ctx.db.add(OpportunityStageHistory(workspace_id=ctx.ws, opportunity_id=opp.id, from_stage=before, to_stage=stage,
                                       amount=opp.amount, changed_by_id=ctx.user.id))
    if stage == "closed_won" and opp.lead_id and (lead := ctx.db.get(Lead, opp.lead_id)):
        lead.status = "converted"


def _check_links(ctx: Ctx, data: dict[str, Any], account_id: uuid.UUID) -> None:
    _check_member(ctx, data.get("owner_id"))
    contact = ctx.optional(Contact, data.get("contact_id"))
    if contact and contact.account_id != account_id:
        raise Invalid("The contact belongs to another account")
    ctx.optional(Lead, data.get("lead_id"))


@router.post("/opportunities", status_code=201, response_model=OpportunityOut, tags=["Sales pipeline"])
def create_opportunity(body: OpportunityIn, ctx: Deals):
    data = body.model_dump()
    ctx.get(Account, body.account_id)
    _check_links(ctx, data, body.account_id)
    if data["probability"] is None:
        data["probability"] = STAGE_PROBABILITY[body.stage]
    opp = Opportunity(id=uuid.uuid4(), workspace_id=ctx.ws, last_activity_at=datetime.now(UTC), **data)
    ctx.db.add(opp)
    ctx.db.flush()
    _move(ctx, opp, body.stage, None)
    log_activity(ctx.db, ctx.ws, "opportunity_created", f"Opportunity created: {opp.name}", account_id=opp.account_id, lead_id=opp.lead_id,
                 opportunity_id=opp.id, user_id=ctx.user.id)
    ctx.db.commit()
    ctx.db.refresh(opp)
    return opp


@router.patch("/opportunities/{opportunity_id}", response_model=OpportunityOut, tags=["Sales pipeline"])
def update_opportunity(opportunity_id: uuid.UUID, body: OpportunityPatch, ctx: Deals):
    opp = ctx.get(Opportunity, opportunity_id)
    data = body.model_dump(exclude_unset=True)
    _check_links(ctx, data, opp.account_id)
    stage = data.pop("stage", None)
    nullable = ("contact_id", "owner_id", "expected_close_date", "next_action")
    for key, value in data.items():
        if value is not None or key in nullable:
            setattr(opp, key, value)
    if stage and stage != opp.stage:
        before = opp.stage
        if data.get("probability") is None:
            opp.probability = STAGE_PROBABILITY[stage]
        _move(ctx, opp, stage, before)
        log_activity(ctx.db, ctx.ws, "stage_change", f"{opp.name}: {before} to {stage}".replace("_", " "), account_id=opp.account_id,
                     lead_id=opp.lead_id, opportunity_id=opp.id, user_id=ctx.user.id)
    opp.last_activity_at = datetime.now(UTC)
    ctx.db.commit()
    ctx.db.refresh(opp)
    return opp


@router.delete("/opportunities/{opportunity_id}", status_code=204, tags=["Sales pipeline"])
def delete_opportunity(opportunity_id: uuid.UUID, ctx: Deals):
    ctx.db.delete(ctx.get(Opportunity, opportunity_id))
    audit(ctx.db, ctx.ws, ctx.user.id, "opportunity.deleted", "opportunity", opportunity_id)
    ctx.db.commit()


@router.get("/opportunities/{opportunity_id}/history", tags=["Sales pipeline"])
def opportunity_history(opportunity_id: uuid.UUID, ctx: Context) -> list[dict[str, Any]]:
    ctx.get(Opportunity, opportunity_id)
    return [{"id": h.id, "from_stage": h.from_stage, "to_stage": h.to_stage, "amount": float(h.amount), "created_at": h.created_at}
            for h in ctx.db.scalars(select(OpportunityStageHistory).where(OpportunityStageHistory.opportunity_id == opportunity_id)
                                    .order_by(OpportunityStageHistory.created_at.desc()))]


@router.post("/opportunities/{opportunity_id}/next-step", tags=["Sales pipeline"])
def next_step(opportunity_id: uuid.UUID, ctx: Annotated[Ctx, Depends(ai_limited)]) -> dict[str, Any]:
    """AI recommendation. It is returned for review and saved only when the user applies it."""
    result = recommend_next_step(ctx.db, ctx.workspace, ctx.get(Opportunity, opportunity_id))
    ctx.db.commit()
    return result.data.model_dump() | {"provider": result.provider, "model": result.model}


# --- signals ---
@router.get("/signals", response_model=Paged[SignalOut], tags=["Buying signals"])
def list_signals(ctx: Context, page: Paging, signal_type: str | None = None, priority: str | None = None, account_id: uuid.UUID | None = None):
    query = select(BuyingSignal).where(BuyingSignal.workspace_id == ctx.ws)
    for column, value in ((BuyingSignal.signal_type, signal_type), (BuyingSignal.priority, priority), (BuyingSignal.account_id, account_id)):
        if value:
            query = query.where(column == value)
    return page.paginate(ctx.db, query.order_by(BuyingSignal.occurred_at.desc()))


@router.post("/signals", status_code=201, response_model=SignalOut, tags=["Buying signals"])
def create_signal(body: SignalIn, ctx: Writer):
    account, lead = ctx.get(Account, body.account_id), ctx.optional(Lead, body.lead_id)
    if lead and lead.account_id != account.id:
        raise Invalid("The lead belongs to another account")
    when = body.occurred_at
    if when:
        when = when if when.tzinfo else when.replace(tzinfo=UTC)
        if when > datetime.now(UTC):
            raise Invalid("The signal date cannot be in the future")
    signal, created = add_signal(ctx.db, ctx.ws, account, lead=lead, **body.model_dump(exclude={"account_id", "lead_id", "occurred_at"}), occurred_at=when)
    if not created:
        raise Conflict("This signal was already recorded", code="duplicate_signal")
    ctx.db.commit()
    return signal


# --- activity feed and search ---
@router.get("/activities", response_model=Paged[ActivityOut], tags=["Activities"])
def list_activities(ctx: Context, page: Paging, type: str | None = None):
    query = select(Activity).where(Activity.workspace_id == ctx.ws, Activity.occurred_at <= func.now())
    if type:
        query = query.where(Activity.type == type)
    return page.paginate(ctx.db, query.order_by(Activity.occurred_at.desc()))


@router.get("/search", tags=["Search"])
def search(ctx: Context, q: Annotated[str, Query(min_length=2, max_length=100)]) -> list[dict[str, Any]]:
    term, out = like(q), []
    full = Lead.first_name + " " + Lead.last_name
    for lead in ctx.db.scalars(select(Lead).where(Lead.workspace_id == ctx.ws, or_(full.ilike(term), Lead.email.ilike(term), Lead.company_name.ilike(term))).limit(6)):
        out.append({"type": "lead", "id": lead.id, "title": lead.full_name, "subtitle": lead.company_name, "link": f"/leads/{lead.id}"})
    for a in ctx.db.scalars(select(Account).where(Account.workspace_id == ctx.ws, or_(Account.name.ilike(term), Account.domain.ilike(term))).limit(5)):
        out.append({"type": "account", "id": a.id, "title": a.name, "subtitle": a.industry or "Account", "link": f"/accounts/{a.id}"})
    person = Contact.first_name + " " + Contact.last_name
    for c in ctx.db.scalars(select(Contact).where(Contact.workspace_id == ctx.ws, or_(person.ilike(term), Contact.email.ilike(term))).limit(5)):
        out.append({"type": "contact", "id": c.id, "title": f"{c.first_name} {c.last_name}".strip(), "subtitle": c.account.name if c.account else c.email,
                    "link": f"/contacts?q={c.email}"})
    for o in ctx.db.scalars(select(Opportunity).where(Opportunity.workspace_id == ctx.ws, Opportunity.name.ilike(term)).limit(4)):
        out.append({"type": "opportunity", "id": o.id, "title": o.name, "subtitle": o.stage.replace("_", " "), "link": f"/pipeline?deal={o.id}"})
    return out
