import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import ForeignKey, Index, Numeric, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import JSON, TZ, Base, TenantMixin
from app.models.crm import FK_ACCOUNT, FK_LEAD, FK_USER, Account, Lead


class LeadScore(Base, TenantMixin):
    __tablename__ = "lead_scores"
    __table_args__ = (Index("ix_lead_scores_lead_time", "lead_id", "created_at"),)
    lead_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(FK_LEAD, ondelete="CASCADE"))
    score: Mapped[int]
    classification: Mapped[str] = mapped_column(String(20))
    breakdown: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
    missing: Mapped[list[str]] = mapped_column(JSON, default=list)
    recommendation: Mapped[str | None] = mapped_column(Text)
    trigger: Mapped[str] = mapped_column(String(60), default="manual")


class BuyingSignal(Base, TenantMixin):
    __tablename__ = "buying_signals"
    __table_args__ = (
        UniqueConstraint("workspace_id", "dedupe_key"),
        Index("ix_signals_ws_time", "workspace_id", "occurred_at"),
    )
    account_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(FK_ACCOUNT, ondelete="CASCADE"), index=True)
    lead_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey(FK_LEAD, ondelete="SET NULL"), index=True)
    signal_type: Mapped[str] = mapped_column(String(40))
    description: Mapped[str] = mapped_column(Text)
    source: Mapped[str] = mapped_column(String(300))
    occurred_at: Mapped[datetime] = mapped_column(TZ)
    confidence: Mapped[str] = mapped_column(String(20), default="medium")
    priority: Mapped[str] = mapped_column(String(20), default="medium")
    recommended_action: Mapped[str | None] = mapped_column(String(300))
    dedupe_key: Mapped[str] = mapped_column(String(64))
    is_synthetic: Mapped[bool] = mapped_column(default=False)
    account: Mapped[Account] = relationship(lazy="joined")
    lead: Mapped[Lead | None] = relationship(lazy="joined")


class ResearchReport(Base, TenantMixin):
    __tablename__ = "ai_research_reports"
    __table_args__ = (Index("ix_research_ws_time", "workspace_id", "created_at"),)
    account_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey(FK_ACCOUNT, ondelete="SET NULL"), index=True)
    lead_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey(FK_LEAD, ondelete="SET NULL"), index=True)
    created_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey(FK_USER, ondelete="SET NULL"))
    company_name: Mapped[str] = mapped_column(String(200))
    provider: Mapped[str] = mapped_column(String(20))  # "demo" or "gemini"
    model: Mapped[str] = mapped_column(String(80))
    input: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    report: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    evidence_quality: Mapped[str] = mapped_column(String(20), default="low")
    input_tokens: Mapped[int] = mapped_column(default=0)
    output_tokens: Mapped[int] = mapped_column(default=0)
    crm_saved_at: Mapped[datetime | None] = mapped_column(TZ)
    is_synthetic: Mapped[bool] = mapped_column(default=False)


class OutreachDraft(Base, TenantMixin):
    __tablename__ = "outreach_drafts"
    __table_args__ = (Index("ix_outreach_ws_time", "workspace_id", "created_at"),)
    lead_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey(FK_LEAD, ondelete="CASCADE"), index=True)
    research_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("ai_research_reports.id", ondelete="SET NULL"))
    created_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey(FK_USER, ondelete="SET NULL"))
    draft_type: Mapped[str] = mapped_column(String(40))
    tone: Mapped[str] = mapped_column(String(30))
    variant: Mapped[int] = mapped_column(default=1)
    subject: Mapped[str] = mapped_column(String(300), default="")
    body: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(20), default="draft")  # draft, approved, rejected
    provider: Mapped[str] = mapped_column(String(20))
    model: Mapped[str] = mapped_column(String(80))
    warnings: Mapped[list[str]] = mapped_column(JSON, default=list)
    params: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    lead: Mapped[Lead | None] = relationship(lazy="joined")


class LLMUsage(Base, TenantMixin):
    __tablename__ = "llm_usage"
    provider: Mapped[str] = mapped_column(String(20))
    model: Mapped[str] = mapped_column(String(80))
    operation: Mapped[str] = mapped_column(String(60))
    input_tokens: Mapped[int] = mapped_column(default=0)
    output_tokens: Mapped[int] = mapped_column(default=0)
    cost_usd: Mapped[Decimal] = mapped_column(Numeric(12, 6), default=0)
