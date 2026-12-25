import uuid
from datetime import UTC, datetime, timedelta
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Header
from sqlalchemy import select

from app.agents.service import cancel as cancel_execution
from app.api.deps import Context, Ctx, Paging, require
from app.core.errors import Invalid
from app.models import AutomationWorkflow, Lead, WorkflowExecution
from app.schemas.common import In, Paged
from app.schemas.ops import ExecutionOut, RunIn, WorkflowIn, WorkflowOut
from app.services.audit import audit
from app.workflows import engine
from app.workflows.conditions import FIELDS, OPERATORS

router = APIRouter(tags=["Automations"])
Editor = Annotated[Ctx, Depends(require("automations:write"))]


def get_execution(ctx: Ctx, execution_id: uuid.UUID) -> WorkflowExecution:
    return ctx.get(WorkflowExecution, execution_id, "Execution")


@router.get("/automations", response_model=list[WorkflowOut])
def list_workflows(ctx: Context):
    return ctx.db.scalars(select(AutomationWorkflow).where(AutomationWorkflow.workspace_id == ctx.ws).order_by(AutomationWorkflow.name)).all()


@router.get("/automations/schema")
def schema(ctx: Context) -> dict[str, Any]:
    """The allowlist the workflow builder is limited to."""
    return {"triggers": engine.TRIGGERS, "actions": engine.ACTION_TYPES, "fields": FIELDS, "operators": OPERATORS}


def _values(body: WorkflowIn) -> dict[str, Any]:
    data = body.model_dump(mode="json")
    data["actions"] = [{"type": a["type"], "params": {k: v for k, v in a["params"].items() if v is not None}} for a in data["actions"]]
    if body.trigger != "scheduled":
        data["schedule_minutes"] = None
    data["next_run_at"] = datetime.now(UTC) + timedelta(minutes=body.schedule_minutes) if data["schedule_minutes"] and body.schedule_minutes else None
    return data


@router.post("/automations", status_code=201, response_model=WorkflowOut)
def create(body: WorkflowIn, ctx: Editor):
    workflow = AutomationWorkflow(id=uuid.uuid4(), workspace_id=ctx.ws, **_values(body))
    ctx.db.add(workflow)
    audit(ctx.db, ctx.ws, ctx.user.id, "automation.created", "automation", workflow.id)
    ctx.db.commit()
    ctx.db.refresh(workflow)
    return workflow


@router.put("/automations/{workflow_id}", response_model=WorkflowOut)
def update(workflow_id: uuid.UUID, body: WorkflowIn, ctx: Editor):
    workflow = ctx.get(AutomationWorkflow, workflow_id, "Workflow")
    for key, value in _values(body).items():
        setattr(workflow, key, value)
    audit(ctx.db, ctx.ws, ctx.user.id, "automation.updated", "automation", workflow.id)
    ctx.db.commit()
    ctx.db.refresh(workflow)
    return workflow


class Toggle(In):
    enabled: bool


@router.patch("/automations/{workflow_id}", response_model=WorkflowOut)
def toggle(workflow_id: uuid.UUID, body: Toggle, ctx: Editor):
    workflow = ctx.get(AutomationWorkflow, workflow_id, "Workflow")
    workflow.enabled = body.enabled
    if body.enabled and workflow.schedule_minutes:
        workflow.next_run_at = datetime.now(UTC) + timedelta(minutes=workflow.schedule_minutes)
    ctx.db.commit()
    ctx.db.refresh(workflow)
    return workflow


@router.delete("/automations/{workflow_id}", status_code=204)
def delete(workflow_id: uuid.UUID, ctx: Editor):
    ctx.db.delete(ctx.get(AutomationWorkflow, workflow_id, "Workflow"))
    audit(ctx.db, ctx.ws, ctx.user.id, "automation.deleted", "automation", workflow_id)
    ctx.db.commit()


@router.post("/automations/{workflow_id}/test")
def test(workflow_id: uuid.UUID, body: RunIn, ctx: Editor) -> dict[str, Any]:
    """Dry run: evaluates the conditions and lists the actions without running them."""
    return engine.dry_run(ctx.get(AutomationWorkflow, workflow_id, "Workflow"), ctx.optional(Lead, body.lead_id), {})


@router.post("/automations/{workflow_id}/run", status_code=202, response_model=ExecutionOut)
def run(workflow_id: uuid.UUID, body: RunIn, ctx: Editor, idempotency_key: Annotated[str | None, Header(max_length=100)] = None):
    """Run now, without checking conditions."""
    workflow = ctx.get(AutomationWorkflow, workflow_id, "Workflow")
    lead = ctx.optional(Lead, body.lead_id)
    if lead is None and any(a["type"] not in engine.LEADLESS_ACTIONS for a in workflow.actions):
        raise Invalid("Choose a lead to run this workflow on")
    execution = engine.start_workflow(ctx.db, workflow, lead, user_id=ctx.user.id,
                                      idempotency_key=f"manual:{workflow.id}:{idempotency_key}" if idempotency_key else None)
    ctx.db.commit()
    ctx.db.refresh(execution)
    return execution


@router.get("/executions", response_model=Paged[ExecutionOut])
def executions(ctx: Context, page: Paging, workflow_id: uuid.UUID | None = None, kind: str | None = None, status: str | None = None,
               lead_id: uuid.UUID | None = None):
    query = select(WorkflowExecution).where(WorkflowExecution.workspace_id == ctx.ws)
    for column, value in ((WorkflowExecution.workflow_id, workflow_id), (WorkflowExecution.kind, kind), (WorkflowExecution.status, status),
                          (WorkflowExecution.lead_id, lead_id)):
        if value:
            query = query.where(column == value)
    return page.paginate(ctx.db, query.order_by(WorkflowExecution.created_at.desc()))


@router.get("/executions/{execution_id}", response_model=ExecutionOut)
def read_execution(execution_id: uuid.UUID, ctx: Context):
    return get_execution(ctx, execution_id)


@router.post("/executions/{execution_id}/retry", status_code=202, response_model=ExecutionOut)
def retry(execution_id: uuid.UUID, ctx: Annotated[Ctx, Depends(require("ai:approve"))]):
    """Resume from the step that failed. Completed steps are not repeated."""
    execution = get_execution(ctx, execution_id)
    if execution.is_synthetic:
        raise Invalid("Sample history cannot be retried")
    engine.retry(ctx.db, execution)
    ctx.db.commit()
    ctx.db.refresh(execution)
    return execution


@router.post("/executions/{execution_id}/cancel", response_model=ExecutionOut)
def cancel(execution_id: uuid.UUID, ctx: Annotated[Ctx, Depends(require("ai:use"))]):
    execution = get_execution(ctx, execution_id)
    cancel_execution(execution)
    ctx.db.commit()
    ctx.db.refresh(execution)
    return execution
