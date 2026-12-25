import uuid
from datetime import datetime
from typing import Annotated, Any, Literal

from pydantic import Field, model_validator

from app.core.constants import DRAFT_TYPES, LEAD_STATUSES, TONES
from app.schemas.common import In, Long, Name, Out, Row, Short, one_of
from app.schemas.crm import LeadRef
from app.services.crm import CONFLICT_STRATEGIES, DEFAULT_MAPPINGS
from app.services.notifications import EVENTS
from app.services.routing import STRATEGIES
from app.services.scoring import DEFAULT_WEIGHTS
from app.workflows.conditions import FIELDS, OPERATORS
from app.workflows.engine import ACTION_TYPES, TRIGGERS


# --- AI ---
class ResearchIn(In):
    company_name: Name
    website: Annotated[str, Field(max_length=255)] | None = None
    industry: Annotated[str, Field(max_length=80)] | None = None
    contact_name: Name | None = None
    contact_title: Name | None = None
    product: Annotated[str, Field(max_length=600)] | None = None
    account_info: Annotated[str, Field(max_length=3000)] | None = None
    approved_sources: Annotated[list[Annotated[str, Field(pattern=r"^https://[^\s]+$", max_length=500)]], Field(max_length=5)] = []
    lead_id: uuid.UUID | None = None
    account_id: uuid.UUID | None = None
    force: bool = False


class ReportOut(Row):
    company_name: str
    account_id: uuid.UUID | None
    lead_id: uuid.UUID | None
    provider: str
    model: str
    input: dict[str, Any]
    report: dict[str, Any]
    evidence_quality: str
    input_tokens: int
    output_tokens: int
    crm_saved_at: datetime | None
    is_synthetic: bool


class ReportSummary(Row):
    company_name: str
    lead_id: uuid.UUID | None
    provider: str
    evidence_quality: str
    is_synthetic: bool


class AgentIn(In):
    lead_id: uuid.UUID
    product: Annotated[str, Field(max_length=600)] | None = None


class DecisionIn(In):
    approved: bool
    note: Short | None = None


class OutreachIn(In):
    lead_id: uuid.UUID
    draft_type: Annotated[str, one_of(DRAFT_TYPES)] = "cold_email"
    tone: Annotated[str, one_of(TONES)] = "professional"
    length: Literal["short", "medium", "long"] = "medium"
    variations: Annotated[int, Field(ge=1, le=3)] = 2
    product: Annotated[str, Field(max_length=600)] | None = None
    target_audience: Short | None = None
    call_to_action: Short | None = None


class DraftPatch(In):
    subject: Short | None = None
    body: Annotated[Long, Field(min_length=1)] | None = None
    status: Literal["draft", "approved", "rejected"] | None = None


class DraftOut(Row):
    lead: LeadRef | None
    draft_type: str
    tone: str
    variant: int
    subject: str
    body: str
    status: str
    provider: str
    model: str
    warnings: list[str]


# --- scoring and routing ---
class ScoreIn(In):
    lead_ids: Annotated[list[uuid.UUID], Field(max_length=500)] = []
    all_leads: bool = False


class ScoringConfig(In):
    weights: dict[str, Annotated[int, Field(ge=0, le=100)]]
    icp: dict[str, Any]

    @model_validator(mode="after")
    def _valid(self) -> "ScoringConfig":
        if set(self.weights) != set(DEFAULT_WEIGHTS):
            raise ValueError(f"weights must contain exactly: {', '.join(DEFAULT_WEIGHTS)}")
        if sum(self.weights.values()) != 100:
            raise ValueError("weights must add up to 100")
        for key, value in self.icp.items():
            if key in ("product_name", "product_description"):
                ok = isinstance(value, str) and 0 < len(value) <= 600
            else:
                ok = key in ("target_industries", "adjacent_industries", "target_sizes", "adjacent_sizes", "relevant_functions") \
                    and isinstance(value, list) and len(value) <= 50 and all(isinstance(v, str) and len(v) <= 80 for v in value)
            if not ok:
                raise ValueError(f"icp.{key} is not valid")
        return self


class Condition(In):
    field: Annotated[str, one_of(FIELDS)]
    op: Annotated[str, one_of(OPERATORS)]
    value: Annotated[str, Field(max_length=300)] | float | Annotated[list[Annotated[str, Field(max_length=100)]], Field(max_length=30)]


class RuleIn(In):
    name: Name
    priority: Annotated[int, Field(ge=1, le=1000)] = 100
    conditions: Annotated[list[Condition], Field(max_length=10)] = []
    strategy: Annotated[str, one_of(STRATEGIES)]
    assignee_ids: Annotated[list[uuid.UUID], Field(max_length=50)] = []
    enabled: bool = True


class RuleOut(Row):
    name: str
    priority: int
    conditions: list[dict[str, Any]]
    strategy: str
    assignee_ids: list[str]
    enabled: bool


# --- automations ---
class ActionParams(In):
    status: Annotated[str, one_of(LEAD_STATUSES)] | None = None
    tone: Annotated[str, one_of(TONES)] | None = None
    draft_type: Annotated[str, one_of(DRAFT_TYPES)] | None = None
    title: Annotated[str, Field(max_length=200)] | None = None
    message: Annotated[str, Field(max_length=1000)] | None = None
    due_days: Annotated[int, Field(ge=0, le=365)] | None = None


class Action(In):
    type: Annotated[str, one_of(ACTION_TYPES)]
    params: ActionParams = ActionParams()

    @model_validator(mode="after")
    def _needs(self) -> "Action":
        if self.type == "update_status" and not self.params.status:
            raise ValueError("update_status needs a status")
        return self


class WorkflowIn(In):
    name: Name
    description: Annotated[str, Field(max_length=1000)] | None = None
    trigger: Annotated[str, one_of(TRIGGERS)]
    conditions: Annotated[list[Condition], Field(max_length=10)] = []
    actions: Annotated[list[Action], Field(min_length=1, max_length=10)]
    enabled: bool = True
    schedule_minutes: Annotated[int, Field(ge=5, le=43200)] | None = None

    @model_validator(mode="after")
    def _schedule(self) -> "WorkflowIn":
        if self.trigger == "scheduled" and not self.schedule_minutes:
            raise ValueError("scheduled workflows need schedule_minutes")
        if self.trigger in ("scheduled", "pipeline_completed") and (
                self.conditions or any(a.type != "create_notification" for a in self.actions)):
            raise ValueError("this trigger has no lead, so it supports only create_notification without conditions")
        return self


class WorkflowOut(Row):
    name: str
    description: str | None
    trigger: str
    conditions: list[dict[str, Any]]
    actions: list[dict[str, Any]]
    enabled: bool
    schedule_minutes: int | None
    next_run_at: datetime | None
    last_run_at: datetime | None
    is_synthetic: bool


class RunIn(In):
    lead_id: uuid.UUID | None = None


class ExecutionOut(Row):
    kind: str
    name: str
    workflow_id: uuid.UUID | None
    lead_id: uuid.UUID | None
    status: str
    trigger: str
    steps: list[dict[str, Any]]
    result: dict[str, Any]
    error: str | None
    attempts: int
    started_at: datetime | None
    finished_at: datetime | None
    duration_ms: int | None
    is_synthetic: bool


# --- pipelines ---
class SourceIn(In):
    name: Name
    type: Literal["rest_api", "hubspot", "synthetic"]
    url: Annotated[str, Field(max_length=500)] | None = None
    since_param: Annotated[str, Field(pattern=r"^[A-Za-z0-9_\-]{1,60}$")] | None = None
    count: Annotated[int, Field(ge=1, le=5000)] | None = None
    schedule_minutes: Annotated[int, Field(ge=5, le=43200)] | None = None
    enabled: bool = True


class SourceOut(Row):
    name: str
    type: str
    config: dict[str, Any]
    schedule_minutes: int | None
    next_run_at: datetime | None
    watermark: str | None
    enabled: bool


class PipelineRunIn(In):
    source_id: uuid.UUID


class PipelineRunOut(Row):
    data_source_id: uuid.UUID | None
    pipeline_name: str
    source_type: str
    status: str
    trigger: str
    extracted: int
    transformed: int
    inserted: int
    updated: int
    duplicates: int
    failed: int
    avg_quality: int | None
    attempts: int
    started_at: datetime | None
    finished_at: datetime | None
    duration_ms: int | None
    error: str | None
    is_synthetic: bool


class PipelineErrorOut(Row):
    row_number: int
    kind: str
    reasons: list[str]
    raw: dict[str, Any]


# --- integrations ---
Prop = Annotated[str, Field(pattern=r"^[a-z][a-z0-9_]{0,99}$")]


class CrmConfig(In):
    direction: Literal["both", "pull", "push"]
    conflict_strategy: Annotated[str, one_of(CONFLICT_STRATEGIES)]
    write_enabled: bool
    mappings: dict[str, dict[str, Prop]]

    @model_validator(mode="after")
    def _known(self) -> "CrmConfig":
        required = {"companies": {"name"}, "contacts": {"email"}, "deals": {"name", "stage"}}
        for kind, fields in self.mappings.items():
            if kind not in DEFAULT_MAPPINGS or set(fields) - set(DEFAULT_MAPPINGS[kind]):
                raise ValueError(f"mappings.{kind} contains unknown fields")
            if required[kind] - set(fields):
                raise ValueError(f"mappings.{kind} must include: {', '.join(sorted(required[kind]))}")
        return self


class SyncLogOut(Row):
    run_id: uuid.UUID
    mode: str
    direction: str
    object_type: str
    external_id: str | None
    operation: str
    error: str | None
    attempts: int
    resolved_at: datetime | None


class NotificationOut(Row):
    event: str
    severity: str
    title: str
    body: str
    link: str | None
    read_at: datetime | None
    slack_status: str


class NotificationPrefs(In):
    slack_enabled: bool
    slack_events: list[Annotated[str, one_of(tuple(EVENTS))]]


class JobOut(Out):
    id: uuid.UUID
    name: str
    interval_seconds: int
    next_run_at: datetime
    last_run_at: datetime | None
    run_count: int
    enabled: bool
