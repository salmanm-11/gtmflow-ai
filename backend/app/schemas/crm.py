import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Any, Literal

from pydantic import EmailStr, Field, computed_field

from app.core.constants import COMPANY_SIZES, CURRENCIES, LEAD_STATUSES, REVENUE_RANGES, SIGNAL_TYPES, STAGES
from app.schemas.common import In, Long, Name, Out, Row, Short, UserRef, one_of

Size = Annotated[str, one_of(COMPANY_SIZES)]
Revenue = Annotated[str, one_of(REVENUE_RANGES)]
Status = Annotated[str, one_of(LEAD_STATUSES)]
Stage = Annotated[str, one_of(STAGES)]
Currency = Annotated[str, one_of(CURRENCIES)]
Money = Annotated[Decimal, Field(ge=0, le=Decimal("999999999999"), decimal_places=2)]


class LeadFields(In):
    last_name: Annotated[str, Field(max_length=100)] | None = None
    job_title: Annotated[str, Field(max_length=160)] | None = None
    phone: Annotated[str, Field(max_length=40)] | None = None
    website: Annotated[str, Field(max_length=255)] | None = None
    industry: Annotated[str, Field(max_length=80)] | None = None
    company_size: Size | None = None
    location: Annotated[str, Field(max_length=120)] | None = None
    annual_revenue_range: Revenue | None = None
    notes: Long | None = None


class LeadIn(LeadFields):
    first_name: Annotated[str, Field(min_length=1, max_length=100)]
    email: EmailStr
    company_name: Annotated[str, Field(min_length=1, max_length=200)]
    source: Annotated[str, one_of(("manual", "website", "referral", "linkedin", "event", "cold_outbound", "content", "partner"))] = "manual"


class LeadPatch(LeadFields):
    first_name: Annotated[str, Field(min_length=1, max_length=100)] | None = None
    email: EmailStr | None = None
    company_name: Annotated[str, Field(min_length=1, max_length=200)] | None = None
    status: Status | None = None


class LeadOut(Row):
    first_name: str
    last_name: str
    job_title: str | None
    company_name: str
    email: str
    phone: str | None
    website: str | None
    industry: str | None
    company_size: str | None
    location: str | None
    source: str
    annual_revenue_range: str | None
    score: int | None
    classification: str | None
    status: str
    data_quality: int | None
    notes: str | None
    last_activity_at: datetime | None
    updated_at: datetime
    external_crm_id: str | None
    crm_synced_at: datetime | None
    is_synthetic: bool
    account_id: uuid.UUID | None
    assigned_to: UserRef | None


class LeadBulk(In):
    lead_ids: Annotated[list[uuid.UUID], Field(min_length=1, max_length=500)]
    action: Literal["assign", "auto_route", "status", "delete", "score"]
    user_id: uuid.UUID | None = None
    status: Status | None = None


class AssignIn(In):
    user_id: uuid.UUID | None


class NoteIn(In):
    text: Annotated[Long, Field(min_length=1)]


class AccountIn(In):
    name: Name
    domain: Annotated[str, Field(max_length=253)] | None = None
    industry: Annotated[str, Field(max_length=80)] | None = None
    company_size: Size | None = None
    annual_revenue_range: Revenue | None = None
    country: Annotated[str, Field(max_length=80)] | None = None
    owner_id: uuid.UUID | None = None
    notes: Long | None = None


class AccountPatch(AccountIn):
    name: Name | None = None  # type: ignore[assignment]


class AccountOut(Row):
    name: str
    domain: str | None
    industry: str | None
    company_size: str | None
    annual_revenue_range: str | None
    country: str | None
    owner: UserRef | None
    notes: str | None
    external_crm_id: str | None
    is_synthetic: bool


class AccountRef(Out):
    id: uuid.UUID
    name: str


class ContactIn(In):
    account_id: uuid.UUID | None = None
    first_name: Annotated[str, Field(min_length=1, max_length=100)]
    last_name: Annotated[str, Field(max_length=100)] = ""
    job_title: Annotated[str, Field(max_length=160)] | None = None
    email: EmailStr
    phone: Annotated[str, Field(max_length=40)] | None = None


class ContactPatch(ContactIn):
    first_name: Annotated[str, Field(min_length=1, max_length=100)] | None = None  # type: ignore[assignment]
    email: EmailStr | None = None  # type: ignore[assignment]


class ContactOut(Row):
    first_name: str
    last_name: str
    job_title: str | None
    email: str
    phone: str | None
    account: AccountRef | None
    external_crm_id: str | None
    is_synthetic: bool


class CommitteeMemberIn(In):
    contact_id: uuid.UUID
    role: Annotated[str, one_of(("champion", "economic_buyer", "technical_buyer", "influencer", "user", "blocker"))]


class OpportunityIn(In):
    name: Name
    account_id: uuid.UUID
    contact_id: uuid.UUID | None = None
    lead_id: uuid.UUID | None = None
    owner_id: uuid.UUID | None = None
    amount: Money = Decimal(0)
    currency: Currency = "USD"
    probability: Annotated[int, Field(ge=0, le=100)] | None = None
    expected_close_date: date | None = None
    stage: Stage = "new_lead"
    next_action: Short | None = None


class OpportunityPatch(In):
    name: Name | None = None
    contact_id: uuid.UUID | None = None
    owner_id: uuid.UUID | None = None
    amount: Money | None = None
    currency: Currency | None = None
    probability: Annotated[int, Field(ge=0, le=100)] | None = None
    expected_close_date: date | None = None
    stage: Stage | None = None
    next_action: Short | None = None


class ContactRef(Out):
    id: uuid.UUID
    first_name: str
    last_name: str


class OpportunityOut(Row):
    name: str
    account: AccountRef
    contact: ContactRef | None
    lead_id: uuid.UUID | None
    owner: UserRef | None
    amount: float
    currency: str
    probability: int
    expected_close_date: date | None
    stage: str
    next_action: str | None
    last_activity_at: datetime | None
    is_synthetic: bool

    @computed_field  # type: ignore[prop-decorator]
    @property
    def weighted_amount(self) -> float:
        return round(self.amount * self.probability / 100, 2)


class ActivityOut(Row):
    type: str
    title: str
    description: str | None
    occurred_at: datetime
    lead_id: uuid.UUID | None
    account_id: uuid.UUID | None
    opportunity_id: uuid.UUID | None
    user: UserRef | None
    meta: dict[str, Any]
    is_synthetic: bool


class SignalIn(In):
    account_id: uuid.UUID
    lead_id: uuid.UUID | None = None
    signal_type: Annotated[str, one_of(SIGNAL_TYPES)]
    description: Annotated[Long, Field(min_length=1)]
    source: Annotated[str, Field(min_length=1, max_length=300)] = "Manual entry"
    occurred_at: datetime | None = None
    confidence: Literal["high", "medium", "low"] = "medium"
    priority: Literal["high", "medium", "low"] | None = None


class LeadRef(Out):
    id: uuid.UUID
    first_name: str
    last_name: str
    company_name: str


class SignalOut(Row):
    account: AccountRef
    lead: LeadRef | None
    signal_type: str
    description: str
    source: str
    occurred_at: datetime
    confidence: str
    priority: str
    recommended_action: str | None
    is_synthetic: bool


class ScoreOut(Row):
    lead_id: uuid.UUID
    score: int
    classification: str
    breakdown: list[dict[str, Any]]
    missing: list[str]
    recommendation: str | None
    trigger: str
