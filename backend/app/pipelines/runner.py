"""Pipeline orchestration: extract, transform, load, post-process, and record every number."""

import hashlib
import json
import logging
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import insert, select, update
from sqlalchemy.orm import Session

from app.core.errors import AppError, Conflict, Invalid
from app.database.session import enqueue
from app.models import DataSource, PipelineError, PipelineRun, Workspace
from app.pipelines import extract
from app.pipelines.load import load_leads
from app.pipelines.synthetic import synthetic_rows
from app.pipelines.transform import RowIssue, transform
from app.services.audit import record_error
from app.services.events import emit
from app.services.leads import queue_new_leads
from app.services.notifications import notify

log = logging.getLogger(__name__)
SOURCE_LABEL = {"csv": "csv_import", "json": "json_import", "rest_api": "rest_api", "webhook": "webhook",
                "hubspot": "hubspot", "synthetic": "website"}


def create_run(db: Session, ws: uuid.UUID, *, name: str, source_type: str, payload: dict[str, Any],
               source: DataSource | None = None, trigger: str = "manual", idempotency_key: str | None = None) -> tuple[PipelineRun, bool]:
    """Create and queue a run. A repeated idempotency key returns the first run instead."""
    if idempotency_key:
        existing = db.scalar(select(PipelineRun).where(
            PipelineRun.workspace_id == ws, PipelineRun.idempotency_key == idempotency_key))
        if existing:
            return existing, False
    run = PipelineRun(id=uuid.uuid4(), workspace_id=ws, data_source_id=source.id if source else None, pipeline_name=name,
                      source_type=source_type, payload=payload, trigger=trigger, idempotency_key=idempotency_key, status="queued")
    db.add(run)
    db.flush()
    enqueue(db, "run_pipeline", run_id=str(run.id))
    return run, True


def file_key(content: bytes, client_key: str | None) -> str | None:
    """Only a client-supplied key makes an upload idempotent; row-level upserts protect the rest."""
    return hashlib.sha256(client_key.encode() + content).hexdigest() if client_key else None


def run_pipeline(db: Session, run_id: uuid.UUID) -> PipelineRun:
    claimed = db.scalar(update(PipelineRun).where(PipelineRun.id == run_id, PipelineRun.status == "queued").values(
        status="running", started_at=datetime.now(UTC), attempts=PipelineRun.attempts + 1, error=None).returning(PipelineRun.id))
    db.commit()
    run = db.get_one(PipelineRun, run_id)
    if not claimed:  # another worker has it, or it already finished
        return run
    try:
        _execute(db, run)
        db.commit()
    except Exception as exc:
        db.rollback()  # nothing from a failed load is kept
        message = exc.message if isinstance(exc, AppError) else f"{type(exc).__name__}: the load was rolled back"
        log.exception("pipeline failed", extra={"run_id": str(run_id)})
        run = db.get_one(PipelineRun, run_id)
        run.status, run.error = "failed", message
        _finish(run)
        record_error(db, f"pipeline:{run.pipeline_name}", message, run.workspace_id)
        notify(db, run.workspace_id, "pipeline_failed", f"Pipeline failed: {run.pipeline_name}", body=message, severity="error",
               link="/pipelines", dedupe_key=f"pipeline:{run.id}:{run.attempts}")
        db.commit()
    return run


def _finish(run: PipelineRun) -> None:
    run.finished_at = datetime.now(UTC)
    if run.started_at:
        run.duration_ms = int((run.finished_at - run.started_at).total_seconds() * 1000)


def _execute(db: Session, run: PipelineRun) -> None:
    source = db.get(DataSource, run.data_source_id) if run.data_source_id else None
    if run.source_type == "hubspot":
        _run_crm(db, run)
        return
    rows = _extract(run, source)
    result = transform(rows, SOURCE_LABEL[run.source_type])
    loaded = load_leads(db, run.workspace_id, result.records, synthetic=run.source_type == "synthetic")
    issues = result.issues + loaded.issues
    _store_issues(db, run, issues)
    run.extracted, run.transformed = len(rows), len(result.records)
    run.inserted, run.updated = len(loaded.inserted_ids), len(loaded.updated_ids)
    run.duplicates = sum(i.kind != "rejected" for i in issues)
    run.failed = sum(i.kind == "rejected" for i in issues)
    run.avg_quality = round(sum(r["data_quality"] for r in result.records) / len(result.records)) if result.records else None
    run.status = "partial" if run.failed else "success"
    if source:
        source.watermark = run.started_at.isoformat() if run.started_at else source.watermark
    queue_new_leads(db, run.workspace_id, loaded.inserted_ids)
    if loaded.updated_ids:
        enqueue(db, "score_leads", workspace_id=str(run.workspace_id), lead_ids=[str(i) for i in loaded.updated_ids], trigger="import")
    _finish(run)
    emit(db, run.workspace_id, "pipeline_completed", key=f"run:{run.id}", data={"source": run.source_type})


def _extract(run: PipelineRun, source: DataSource | None) -> list[dict[str, Any]]:
    if "rows" in run.payload:
        return run.payload["rows"]
    if run.source_type == "synthetic":
        seed = (source.config.get("seed", 1) if source else 1)
        return synthetic_rows(int((source.config if source else run.payload).get("count", 50)), seed)
    if run.source_type == "rest_api" and source:
        return extract.fetch_rest(source.config["url"], since=source.watermark,
                                  since_param=source.config.get("since_param") or "updated_since")
    raise Invalid("This run has no input data to process")


def _run_crm(db: Session, run: PipelineRun) -> None:
    from app.services.crm import CrmSync

    run_id, workspace = run.id, db.get_one(Workspace, run.workspace_id)
    result = CrmSync(db, workspace).run()
    run = db.get_one(PipelineRun, run_id)
    run.inserted, run.updated = result["created"], result["updated"]
    run.duplicates, run.failed = result["skipped"], result["failed"]
    run.extracted = run.transformed = sum(result[k] for k in ("created", "updated", "skipped", "conflict", "failed"))
    run.status = "partial" if result["failed"] else "success"
    _finish(run)


def _store_issues(db: Session, run: PipelineRun, issues: list[RowIssue]) -> None:
    db.query(PipelineError).filter(PipelineError.run_id == run.id).delete()
    if issues:
        db.execute(insert(PipelineError), [
            {"workspace_id": run.workspace_id, "run_id": run.id, "row_number": i.row_number, "kind": i.kind,
             "reasons": i.reasons, "raw": json.loads(json.dumps(i.raw, default=str))} for i in issues])


def retry_run(db: Session, run: PipelineRun) -> None:
    if run.status != "failed":
        raise Conflict("Only failed runs can be retried")
    run.status = "queued"
    db.flush()
    enqueue(db, "run_pipeline", run_id=str(run.id))


def start_source(db: Session, source: DataSource, *, trigger: str, idempotency_key: str | None = None) -> PipelineRun:
    if source.type in ("csv", "json"):
        raise Invalid("File sources run when a file is uploaded")
    if source.type == "webhook":
        raise Invalid("Webhook sources run when an event arrives")
    run, _ = create_run(db, source.workspace_id, name=source.name, source_type=source.type, payload={}, source=source,
                        trigger=trigger, idempotency_key=idempotency_key)
    if source.schedule_minutes:
        source.next_run_at = datetime.now(UTC) + timedelta(minutes=source.schedule_minutes)
    return run
