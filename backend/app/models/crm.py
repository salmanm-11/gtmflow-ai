import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import CheckConstraint, ForeignKey, Index, Numeric, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.constants import STAGES
from app.database.base import JSON, TZ, Base, TenantMixin
from app.models.identity import User

FK_ACCOUNT = "accounts.id"
FK_LEAD = "leads.id"
FK_USER = "users.id"


class Account(Base, TenantMixin):
    __tablename__ = "accounts"
    __table_args__ = (
        UniqueConstraint("workspace_id", "domain"),
        Index("ix_accounts_ws_norm", "workspace_id", "normalized_name"),
    )
    name: Mapped[str] = mapped_column(String(200))
    normalized_name: Mapped[str] = mapped_column(String(200))
    domain: Mapped[str | None] = mapped_column(String(253))
    industry: Mapped[str | None] = mapped_column(String(80))
    company_size: Mapped[str | None] = mapped_column(String(20))
    annual_revenue_range: Mapped[str | None] = mapped_column(String(30))
    country: Mapped[str | None] = mapped_column(String(80))
    owner_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey(FK_USER, ondelete="SET NULL"), index=True)
    notes: Mapped[str | None] = mapped_column(Text)
    external_crm_id: Mapped[str | None] = mapped_column(String(64))
    crm_synced_at: Mapped[datetime | None] = mapped_column(TZ)
    crm_hash: Mapped[str | None] = mapped_column(String(64))
    is_synthetic: Mapped[bool] = mapped_column(default=False)
    owner: Mapped[User | None] = relationship(lazy="joined")


class Contact(Base, TenantMixin):
    __tablename__ = "contacts"
    __table_args__ = (UniqueConstraint("workspace_id", "email"),)
    account_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey(FK_ACCOUNT, ondelete="SET NULL"), index=True)
    first_name: Mapped[str] = mapped_column(String(100))
    last_name: Mapped[str] = mapped_column(String(100), default="")
    job_title: Mapped[str | None] = mapped_column(String(160))
    email: Mapped[str] = mapped_column(String(320))
    phone: Mapped[str | None] = mapped_column(String(40))
    external_crm_id: Mapped[str | None] = mapped_column(String(64))
    crm_synced_at: Mapped[datetime | None] = mapped_column(TZ)
    crm_hash: Mapped[str | None] = mapped_column(String(64))
    is_synthetic: Mapped[bool] = mapped_column(default=False)
    account: Mapped[Account | None] = relationship(lazy="joined")


class Lead(Base, TenantMixin):
    __tablename__ = "leads"
    __table_args__ = (
        UniqueConstraint("workspace_id", "email"),
        Index("ix_leads_ws_created", "workspace_id", "created_at"),
        Index("ix_leads_ws_score", "workspace_id", "score"),
        Index("ix_leads_ws_status", "workspace_id", "status"),
        Index("ix_leads_ws_assignee", "workspace_id", "assigned_to_id"),
        CheckConstraint("score IS NULL OR score BETWEEN 0 AND 100", name="score"),
    )
    first_name: Mapped[str] = mapped_column(String(100))
    last_name: Mapped[str] = mapped_column(String(100), default="")
    job_title: Mapped[str | None] = mapped_column(String(160))
    company_name: Mapped[str] = mapped_column(String(200))
    email: Mapped[str] = mapped_column(String(320))
    phone: Mapped[str | None] = mapped_column(String(40))
    website: Mapped[str | None] = mapped_column(String(255))
    industry: Mapped[str | None] = mapped_column(String(80))
    company_size: Mapped[str | None] = mapped_column(String(20))
    location: Mapped[str | None] = mapped_column(String(120))
    source: Mapped[str] = mapped_column(String(40), default="manual")
    source_ref: Mapped[str | None] = mapped_column(String(200))
    ingested_at: Mapped[datetime | None] = mapped_column(TZ)
    annual_revenue_range: Mapped[str | None] = mapped_column(String(30))
    score: Mapped[int | None]
    classification: Mapped[str | None] = mapped_column(String(20))
    status: Mapped[str] = mapped_column(String(30), default="new")
    data_quality: Mapped[int | None]
    notes: Mapped[str | None] = mapped_column(Text)
    last_activity_at: Mapped[datetime | None] = mapped_column(TZ)
    external_crm_id: Mapped[str | None] = mapped_column(String(64))
    crm_synced_at: Mapped[datetime | None] = mapped_column(TZ)
    crm_hash: Mapped[str | None] = mapped_column(String(64))
    is_synthetic: Mapped[bool] = mapped_column(default=False)
    account_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey(FK_ACCOUNT, ondelete="SET NULL"), index=True)
    assigned_to_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey(FK_USER, ondelete="SET NULL"))
    assigned_to: Mapped[User | None] = relationship(lazy="joined")
    account: Mapped[Account | None] = relationship()

    @property
    def full_name(self) -> str:
        return f"{self.first_name} {self.last_name}".strip()


class BuyingCommittee(Base, TenantMixin):
    __tablename__ = "buying_committees"
    account_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(FK_ACCOUNT, ondelete="CASCADE"), unique=True)
    name: Mapped[str] = mapped_column(String(160), default="Buying committee")
    members: Mapped[list["BuyingCommitteeMember"]] = relationship(cascade="all, delete-orphan", lazy="selectin")


class BuyingCommitteeMember(Base, TenantMixin):
    __tablename__ = "buying_committee_members"
    __table_args__ = (UniqueConstraint("committee_id", "contact_id"),)
    committee_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("buying_committees.id", ondelete="CASCADE"))
    contact_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("contacts.id", ondelete="CASCADE"), index=True)
    role: Mapped[str] = mapped_column(String(40))  # champion, economic_buyer, influencer, ...
    contact: Mapped[Contact] = relationship(lazy="joined")


class Opportunity(Base, TenantMixin):
    __tablename__ = "opportunities"
    __table_args__ = (
        CheckConstraint(f"stage IN {STAGES}", name="stage"),
        CheckConstraint("probability BETWEEN 0 AND 100", name="probability"),
        CheckConstraint("amount >= 0", name="amount"),
        Index("ix_opps_ws_stage", "workspace_id", "stage"),
    )
    name: Mapped[str] = mapped_column(String(200))
    account_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(FK_ACCOUNT, ondelete="CASCADE"), index=True)
    contact_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("contacts.id", ondelete="SET NULL"))
    lead_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey(FK_LEAD, ondelete="SET NULL"))
    owner_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey(FK_USER, ondelete="SET NULL"), index=True)
    amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), default=0)
    currency: Mapped[str] = mapped_column(String(3), default="USD")
    probability: Mapped[int] = mapped_column(default=5)
    expected_close_date: Mapped[date | None]
    stage: Mapped[str] = mapped_column(String(30), default="new_lead")
    next_action: Mapped[str | None] = mapped_column(String(300))
    last_activity_at: Mapped[datetime | None] = mapped_column(TZ)
    closed_at: Mapped[datetime | None] = mapped_column(TZ)
    external_crm_id: Mapped[str | None] = mapped_column(String(64))
    crm_synced_at: Mapped[datetime | None] = mapped_column(TZ)
    crm_hash: Mapped[str | None] = mapped_column(String(64))
    is_synthetic: Mapped[bool] = mapped_column(default=False)
    account: Mapped[Account] = relationship(lazy="joined")
    contact: Mapped[Contact | None] = relationship(lazy="joined")
    owner: Mapped[User | None] = relationship(lazy="joined")


class OpportunityStageHistory(Base, TenantMixin):
    __tablename__ = "opportunity_stage_history"
    opportunity_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("opportunities.id", ondelete="CASCADE"), index=True)
    from_stage: Mapped[str | None] = mapped_column(String(30))
    to_stage: Mapped[str] = mapped_column(String(30))
    amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), default=0)
    changed_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey(FK_USER, ondelete="SET NULL"))


class Activity(Base, TenantMixin):
    __tablename__ = "activities"
    __table_args__ = (Index("ix_activities_ws_time", "workspace_id", "occurred_at"),)
    lead_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey(FK_LEAD, ondelete="CASCADE"), index=True)
    account_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey(FK_ACCOUNT, ondelete="CASCADE"), index=True)
    opportunity_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("opportunities.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey(FK_USER, ondelete="SET NULL"))
    type: Mapped[str] = mapped_column(String(40))
    title: Mapped[str] = mapped_column(String(300))
    description: Mapped[str | None] = mapped_column(Text)
    meta: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    occurred_at: Mapped[datetime] = mapped_column(TZ)
    is_synthetic: Mapped[bool] = mapped_column(default=False)
    user: Mapped[User | None] = relationship(lazy="joined")
