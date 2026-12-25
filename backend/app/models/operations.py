import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import ForeignKey, Index, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import JSON, TZ, Base, IdMixin, TenantMixin, TimestampMixin
from app.models.crm import FK_LEAD, FK_USER


class Integration(Base, TenantMixin):
    __tablename__ = "integrations"
    __table_args__ = (UniqueConstraint("workspace_id", "provider"),)
    provider: Mapped[str] = mapped_column(String(30))
    status: Mapped[str] = mapped_column(String(30), default="not_tested")
    config: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    cursors: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    last_sync_at: Mapped[datetime | None] = mapped_column(TZ)
    last_error: Mapped[str | None] = mapped_column(Text)


class CrmSyncLog(Base, TenantMixin):
    __tablename__ = "crm_sync_logs"
    __table_args__ = (Index("ix_crm_logs_ws_time", "workspace_id", "created_at"),)
    run_id: Mapped[uuid.UUID] = mapped_column(index=True)
    mode: Mapped[str] = mapped_column(String(10))  # demo or live
    direction: Mapped[str] = mapped_column(String(10))
    object_type: Mapped[str] = mapped_column(String(20))
    local_id: Mapped[uuid.UUID | None]
    external_id: Mapped[str | None] = mapped_column(String(64))
    operation: Mapped[str] = mapped_column(String(20))  # created, updated, skipped, conflict, failed
    error: Mapped[str | None] = mapped_column(Text)
    attempts: Mapped[int] = mapped_column(default=1)
    resolved_at: Mapped[datetime | None] = mapped_column(TZ)


class MockCrmRecord(Base, TenantMixin):
    """Storage behind the demo CRM adapter, so demo syncs have a real other side."""

    __tablename__ = "mock_crm_records"
    __table_args__ = (UniqueConstraint("workspace_id", "object_type", "external_id"),)
    object_type: Mapped[str] = mapped_column(String(20))
    external_id: Mapped[str] = mapped_column(String(64))
    properties: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    modified_at: Mapped[datetime] = mapped_column(TZ, index=True)


class DataSource(Base, TenantMixin):
    __tablename__ = "data_sources"
    __table_args__ = (UniqueConstraint("workspace_id", "name"),)
    name: Mapped[str] = mapped_column(String(160))
    type: Mapped[str] = mapped_column(String(30))  # csv, json, rest_api, hubspot, webhook, synthetic
    config: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    schedule_minutes: Mapped[int | None]
    next_run_at: Mapped[datetime | None] = mapped_column(TZ)
    watermark: Mapped[str | None] = mapped_column(String(80))
    enabled: Mapped[bool] = mapped_column(default=True)


class PipelineRun(Base, TenantMixin):
    __tablename__ = "pipeline_runs"
    __table_args__ = (
        UniqueConstraint("workspace_id", "idempotency_key"),
        Index("ix_runs_ws_time", "workspace_id", "created_at"),
    )
    data_source_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("data_sources.id", ondelete="SET NULL"), index=True)
    pipeline_name: Mapped[str] = mapped_column(String(160))
    source_type: Mapped[str] = mapped_column(String(30))
    status: Mapped[str] = mapped_column(String(20), default="queued")
    idempotency_key: Mapped[str | None] = mapped_column(String(120))
    trigger: Mapped[str] = mapped_column(String(30), default="manual")
    payload: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)  # inputs, kept for retries
    extracted: Mapped[int] = mapped_column(default=0)
    transformed: Mapped[int] = mapped_column(default=0)
    inserted: Mapped[int] = mapped_column(default=0)
    updated: Mapped[int] = mapped_column(default=0)
    duplicates: Mapped[int] = mapped_column(default=0)
    failed: Mapped[int] = mapped_column(default=0)
    avg_quality: Mapped[int | None]
    attempts: Mapped[int] = mapped_column(default=0)
    started_at: Mapped[datetime | None] = mapped_column(TZ)
    finished_at: Mapped[datetime | None] = mapped_column(TZ)
    duration_ms: Mapped[int | None]
    error: Mapped[str | None] = mapped_column(Text)
    is_synthetic: Mapped[bool] = mapped_column(default=False)


class PipelineError(Base, TenantMixin):
    __tablename__ = "pipeline_errors"
    run_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("pipeline_runs.id", ondelete="CASCADE"), index=True)
    row_number: Mapped[int]
    kind: Mapped[str] = mapped_column(String(30))  # rejected, duplicate, possible_duplicate
    reasons: Mapped[list[str]] = mapped_column(JSON, default=list)
    raw: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)


class RoutingRule(Base, TenantMixin):
    __tablename__ = "routing_rules"
    name: Mapped[str] = mapped_column(String(160))
    priority: Mapped[int] = mapped_column(default=100)
    conditions: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
    strategy: Mapped[str] = mapped_column(String(30))
    assignee_ids: Mapped[list[str]] = mapped_column(JSON, default=list)
    enabled: Mapped[bool] = mapped_column(default=True)


class AssignmentHistory(Base, TenantMixin):
    __tablename__ = "assignment_history"
    lead_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(FK_LEAD, ondelete="CASCADE"), index=True)
    from_user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey(FK_USER, ondelete="SET NULL"))
    to_user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey(FK_USER, ondelete="SET NULL"))
    rule_name: Mapped[str] = mapped_column(String(160))
    reason: Mapped[str] = mapped_column(Text)


class AutomationWorkflow(Base, TenantMixin):
    __tablename__ = "automation_workflows"
    name: Mapped[str] = mapped_column(String(160))
    description: Mapped[str | None] = mapped_column(Text)
    trigger: Mapped[str] = mapped_column(String(40))
    conditions: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
    actions: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
    enabled: Mapped[bool] = mapped_column(default=True)
    schedule_minutes: Mapped[int | None]
    next_run_at: Mapped[datetime | None] = mapped_column(TZ)
    last_run_at: Mapped[datetime | None] = mapped_column(TZ)
    is_synthetic: Mapped[bool] = mapped_column(default=False)


class WorkflowExecution(Base, TenantMixin):
    __tablename__ = "workflow_executions"
    __table_args__ = (
        UniqueConstraint("workspace_id", "idempotency_key"),
        Index("ix_exec_ws_time", "workspace_id", "created_at"),
    )
    kind: Mapped[str] = mapped_column(String(20))  # automation or research_agent
    name: Mapped[str] = mapped_column(String(200))
    workflow_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("automation_workflows.id", ondelete="SET NULL"), index=True)
    lead_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey(FK_LEAD, ondelete="SET NULL"), index=True)
    created_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey(FK_USER, ondelete="SET NULL"))
    status: Mapped[str] = mapped_column(String(30), default="queued")
    trigger: Mapped[str] = mapped_column(String(60), default="manual")
    context: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    steps: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
    result: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    error: Mapped[str | None] = mapped_column(Text)
    attempts: Mapped[int] = mapped_column(default=0)
    idempotency_key: Mapped[str | None] = mapped_column(String(160))
    is_test: Mapped[bool] = mapped_column(default=False)
    started_at: Mapped[datetime | None] = mapped_column(TZ)
    finished_at: Mapped[datetime | None] = mapped_column(TZ)
    duration_ms: Mapped[int | None]
    is_synthetic: Mapped[bool] = mapped_column(default=False)


class ScheduledJob(Base, IdMixin, TimestampMixin):
    """Deployment-wide jobs, executed by the scheduler tick."""

    __tablename__ = "scheduled_jobs"
    name: Mapped[str] = mapped_column(String(80), unique=True)
    task: Mapped[str] = mapped_column(String(80))
    interval_seconds: Mapped[int]
    next_run_at: Mapped[datetime] = mapped_column(TZ)
    last_run_at: Mapped[datetime | None] = mapped_column(TZ)
    run_count: Mapped[int] = mapped_column(default=0)
    enabled: Mapped[bool] = mapped_column(default=True)


class Notification(Base, TenantMixin):
    __tablename__ = "notifications"
    __table_args__ = (
        UniqueConstraint("workspace_id", "dedupe_key"),
        Index("ix_notifications_ws_time", "workspace_id", "created_at"),
    )
    user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey(FK_USER, ondelete="CASCADE"), index=True)
    event: Mapped[str] = mapped_column(String(40))
    severity: Mapped[str] = mapped_column(String(20), default="info")
    title: Mapped[str] = mapped_column(String(300))
    body: Mapped[str] = mapped_column(Text, default="")
    link: Mapped[str | None] = mapped_column(String(300))
    fields: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    read_at: Mapped[datetime | None] = mapped_column(TZ)
    dedupe_key: Mapped[str] = mapped_column(String(200))
    slack_status: Mapped[str] = mapped_column(String(20), default="disabled")


class AuditLog(Base, TenantMixin):
    __tablename__ = "audit_logs"
    __table_args__ = (Index("ix_audit_ws_time", "workspace_id", "created_at"),)
    user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey(FK_USER, ondelete="SET NULL"))
    action: Mapped[str] = mapped_column(String(80))
    entity_type: Mapped[str] = mapped_column(String(60))
    entity_id: Mapped[str | None] = mapped_column(String(64))
    meta: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    request_id: Mapped[str | None] = mapped_column(String(64))


class WebhookEvent(Base, TenantMixin):
    __tablename__ = "webhook_events"
    __table_args__ = (UniqueConstraint("workspace_id", "provider", "external_event_id"),)
    provider: Mapped[str] = mapped_column(String(30))
    external_event_id: Mapped[str] = mapped_column(String(160))
    event_type: Mapped[str] = mapped_column(String(80))
    payload: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    status: Mapped[str] = mapped_column(String(20), default="received")
    error: Mapped[str | None] = mapped_column(Text)
    processed_at: Mapped[datetime | None] = mapped_column(TZ)


class DeadLetter(Base, IdMixin, TimestampMixin):
    __tablename__ = "dead_letters"
    workspace_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), index=True)
    task: Mapped[str] = mapped_column(String(80))
    payload: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    error: Mapped[str] = mapped_column(Text)
    attempts: Mapped[int] = mapped_column(default=1)
    status: Mapped[str] = mapped_column(String(20), default="open")  # open, retried


class ErrorLog(Base, IdMixin, TimestampMixin):
    __tablename__ = "error_logs"
    workspace_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), index=True)
    source: Mapped[str] = mapped_column(String(80))
    message: Mapped[str] = mapped_column(Text)
    request_id: Mapped[str | None] = mapped_column(String(64))
