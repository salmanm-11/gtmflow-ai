"""Two-way CRM synchronisation with field mapping, conflict rules and per-record error isolation."""

import hashlib
import json
import uuid
from collections import Counter
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, date, datetime
from decimal import Decimal, InvalidOperation
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.constants import STAGE_PROBABILITY, STAGES
from app.core.errors import AppError, Conflict, Forbidden, IntegrationError
from app.database.session import advisory_lock
from app.integrations.crm import CrmAdapter, CrmRecord, HubSpotAdapter, MockCrmAdapter
from app.models import Account, Contact, CrmSyncLog, Integration, Lead, Opportunity, Workspace
from app.services.ai import is_live
from app.services.audit import log_activity, record_error
from app.services.events import emit
from app.services.notifications import notify
from app.utils import normalize as n

DEFAULT_MAPPINGS = {
    "companies": {"name": "name", "domain": "domain", "industry": "gtmflow_industry", "country": "country"},
    "contacts": {"email": "email", "first_name": "firstname", "last_name": "lastname", "job_title": "jobtitle", "phone": "phone"},
    "deals": {"name": "dealname", "amount": "amount", "stage": "dealstage", "expected_close_date": "closedate"},
}
# HubSpot's `industry` property is a fixed enumeration, so it is left out by default for live use.
LIVE_MAPPINGS = DEFAULT_MAPPINGS | {"companies": {"name": "name", "domain": "domain", "country": "country"}}
HUBSPOT_STAGES = {
    "new_lead": "appointmentscheduled", "contacted": "appointmentscheduled", "qualified": "qualifiedtobuy",
    "discovery": "presentationscheduled", "proposal": "decisionmakerboughtin", "negotiation": "contractsent",
    "closed_won": "closedwon", "closed_lost": "closedlost",
}
DEFAULT_CONFIG: dict[str, Any] = {"direction": "both", "conflict_strategy": "most_recent", "write_enabled": False,
                                  "push_limit": 500}
CONFLICT_STRATEGIES = ("most_recent", "crm_wins", "local_wins")
MAX_LENGTH = {"name": 200, "country": 80, "industry": 80, "first_name": 100, "last_name": 100, "job_title": 160}
Row = Any


@dataclass(frozen=True)
class Spec:
    kind: str
    model: Any
    key: str | None  # natural key used to match records that were never linked


SPECS = (Spec("companies", Account, "domain"), Spec("contacts", Contact, "email"),
         Spec("contacts", Lead, "email"), Spec("deals", Opportunity, None))


def get_integration(db: Session, workspace_id: uuid.UUID) -> Integration:
    row = db.scalar(select(Integration).where(Integration.workspace_id == workspace_id, Integration.provider == "hubspot"))
    if row is None:
        row = Integration(workspace_id=workspace_id, provider="hubspot", config=dict(DEFAULT_CONFIG), cursors={})
        db.add(row)
        db.flush()
    return row


def get_adapter(db: Session, workspace: Workspace) -> CrmAdapter:
    return HubSpotAdapter() if is_live(workspace) else MockCrmAdapter(db, workspace.id)


def mappings(integration: Integration, live: bool) -> dict[str, dict[str, str]]:
    return (LIVE_MAPPINGS if live else DEFAULT_MAPPINGS) | integration.config.get("mappings", {})


class CrmSync:
    def __init__(self, db: Session, workspace: Workspace, adapter: CrmAdapter | None = None):
        self.db, self.ws = db, workspace
        self.adapter = adapter or get_adapter(db, workspace)
        self.integration = get_integration(db, workspace.id)
        self.config = DEFAULT_CONFIG | self.integration.config
        self.live = self.adapter.mode == "live"
        self.maps = mappings(self.integration, self.live)
        self.run_id = uuid.uuid4()
        self.counts: Counter[str] = Counter()

    # -- whole run -------------------------------------------------------------------------------
    def run(self) -> dict[str, Any]:
        with advisory_lock(f"crm:{self.ws.id}") as locked:
            if not locked:
                raise Conflict("A CRM synchronization is already running")
            try:
                return self._run()
            except AppError as exc:
                self.db.rollback()
                integration = get_integration(self.db, self.ws.id)
                integration.status, integration.last_error = "error", exc.message
                record_error(self.db, "crm_sync", exc.message, self.ws.id)
                notify(self.db, self.ws.id, "crm_sync_error", "CRM synchronization failed", body=exc.message,
                       severity="error", link="/crm", dedupe_key=f"crm:{exc.code}:{datetime.now(UTC):%Y%m%d%H}")
                self.db.commit()
                raise

    def _run(self) -> dict[str, Any]:
        started = datetime.now(UTC)
        direction = self.config["direction"]
        if direction in ("both", "pull"):
            for kind in ("companies", "contacts", "deals"):
                since = self.integration.cursors.get(kind)
                newest = datetime.fromisoformat(since) if since else None
                for record in self.adapter.modified_since(kind, newest, self.props(kind)):
                    self.pull(kind, record)
                    newest = max(newest or record.modified_at, record.modified_at)
                    if self.counts["processed"] % 200 == 0:
                        self.db.commit()
                if newest:  # the cursor moves only after the whole object type was read
                    self.integration.cursors = self.integration.cursors | {kind: newest.isoformat()}
                self.db.commit()
        if direction in ("both", "push") and self.config["write_enabled"]:
            for spec in SPECS:
                for row in self._dirty(spec):
                    self.push(spec, row)
                self.db.commit()
        self.integration.status = "connected"
        self.integration.last_error = None
        self.integration.last_sync_at = datetime.now(UTC)
        if self.counts["failed"]:
            notify(self.db, self.ws.id, "crm_sync_error", f"{self.counts['failed']} CRM record(s) failed to sync",
                   severity="warning", link="/crm", dedupe_key=f"crm-run:{self.run_id}")
        self.db.commit()
        return {"run_id": str(self.run_id), "mode": self.adapter.mode, "write_enabled": self.config["write_enabled"],
                "duration_ms": int((datetime.now(UTC) - started).total_seconds() * 1000),
                **{k: self.counts[k] for k in ("created", "updated", "skipped", "conflict", "failed")}}

    def props(self, kind: str) -> list[str]:
        return list(self.maps[kind].values())

    def _dirty(self, spec: Spec) -> Iterator[Row]:
        m = spec.model
        return iter(self.db.scalars(select(m).where(
            m.workspace_id == self.ws.id, or_(m.crm_synced_at.is_(None), m.updated_at > m.crm_synced_at))
            .order_by(m.updated_at).limit(self.config["push_limit"])).all())

    # -- one record ------------------------------------------------------------------------------
    def to_remote(self, kind: str, row: Row) -> dict[str, Any]:
        out = {}
        for attr, prop in self.maps[kind].items():
            value = getattr(row, attr, None)
            if attr == "stage" and value and self.live:
                value = HUBSPOT_STAGES[value]
            if value not in (None, ""):
                out[prop] = value.isoformat() if isinstance(value, date) else str(value)
        return out

    def to_local(self, kind: str, properties: dict[str, Any]) -> dict[str, Any]:
        """Remote values are untrusted: normalise them and drop anything invalid."""
        out: dict[str, Any] = {}
        for attr, prop in self.maps[kind].items():
            value: Any = n.clean(properties.get(prop))
            if value is None:
                continue
            if attr == "email":
                value = n.normalize_email(value)
            elif attr == "phone":
                value = n.normalize_phone(value)
            elif attr == "domain":
                value = n.normalize_domain(value)
            elif attr == "industry":
                value = n.normalize_industry(value)
            elif attr == "country":
                value = n.normalize_country(value)
            elif attr == "amount":
                try:
                    value = max(Decimal(0), Decimal(value).quantize(Decimal("0.01")))
                except InvalidOperation:
                    value = None
            elif attr == "stage":
                value = {v: k for k, v in HUBSPOT_STAGES.items()}.get(value, value)
                value = value if value in STAGES else None
            elif attr == "expected_close_date":
                try:
                    value = date.fromisoformat(value[:10])
                except ValueError:
                    value = None
            if value is not None:
                out[attr] = value[:MAX_LENGTH[attr]] if attr in MAX_LENGTH else value
        return out

    def _hash(self, kind: str, row: Row) -> str:
        return hashlib.sha256(json.dumps(self.to_remote(kind, row), sort_keys=True).encode()).hexdigest()

    def _mark(self, kind: str, row: Row, external_id: str) -> None:
        now = datetime.now(UTC)
        row.external_crm_id, row.crm_hash = external_id, self._hash(kind, row)
        row.crm_synced_at = row.updated_at = now  # equal stamps mean "clean"

    def pull(self, kind: str, record: CrmRecord) -> None:
        for spec in (s for s in SPECS if s.kind == kind):
            self._guard(spec, None, record.id, "pull", lambda s=spec: self._pull(s, record))

    def _pull(self, spec: Spec, record: CrmRecord) -> str | None:
        m, values = spec.model, self.to_local(spec.kind, record.properties)
        match = [m.external_crm_id == record.id]
        if spec.key and values.get(spec.key):
            match.append(getattr(m, spec.key) == values[spec.key])
        row = self.db.scalar(select(m).where(m.workspace_id == self.ws.id, or_(*match))
                             .order_by((m.external_crm_id == record.id).desc()).limit(1))
        if row is None:
            return self._create_local(spec, record, values)
        changed = {k: v for k, v in values.items() if getattr(row, k) != v}
        if not changed:
            self._mark(spec.kind, row, record.id)
            return None
        dirty = row.crm_synced_at is not None and row.crm_hash != self._hash(spec.kind, row)
        operation = "conflict" if dirty else "updated"
        strategy = self.config["conflict_strategy"]
        if dirty and (strategy == "local_wins" or (strategy == "most_recent" and row.updated_at > record.modified_at)):
            row.external_crm_id = record.id  # keep local values; the push phase sends them
            return operation
        before_stage = getattr(row, "stage", None)
        for key, value in changed.items():
            setattr(row, key, value)
        if isinstance(row, Account):
            row.normalized_name = n.company_key(row.name)
        if isinstance(row, Opportunity) and row.stage != before_stage:
            row.probability = STAGE_PROBABILITY[row.stage]
            row.closed_at = datetime.now(UTC) if row.stage.startswith("closed_") else None
        self._mark(spec.kind, row, record.id)
        if isinstance(row, Lead):
            log_activity(self.db, self.ws.id, "crm_update", "Updated from CRM", lead_id=row.id, account_id=row.account_id,
                         fields=sorted(changed))
            emit(self.db, self.ws.id, "crm_record_changed", lead=row, key=f"crm:{record.id}:{record.modified_at.isoformat()}")
        return operation

    def _create_local(self, spec: Spec, record: CrmRecord, values: dict[str, Any]) -> str | None:
        if spec.model is Account and values.get("name"):
            row: Row = Account(workspace_id=self.ws.id, normalized_name=n.company_key(values["name"]), **values)
        elif spec.model is Contact and values.get("email"):
            domain = n.company_domain(None, values["email"])
            account_id = self.db.scalar(select(Account.id).where(
                Account.workspace_id == self.ws.id, Account.domain == domain)) if domain else None
            values.setdefault("first_name", values["email"].split("@")[0])
            row = Contact(workspace_id=self.ws.id, account_id=account_id, **values)
        else:
            return None  # leads are never created from contacts; deals need a local account
        self.db.add(row)
        self.db.flush()
        self._mark(spec.kind, row, record.id)
        return "created"

    def push(self, spec: Spec, row: Row) -> str | None:
        return self._guard(spec, row.id, row.external_crm_id, "push", lambda: self._push(spec, row))

    def _push(self, spec: Spec, row: Row) -> str | None:
        if row.external_crm_id and row.crm_hash == self._hash(spec.kind, row):
            self._mark(spec.kind, row, row.external_crm_id)
            return None
        properties = self.to_remote(spec.kind, row)
        external_id, operation = row.external_crm_id, "updated"
        if not external_id:  # look first, so a retry after a crash cannot create a duplicate
            key = spec.key or "name"
            value = getattr(row, key)
            found = self.adapter.find(spec.kind, self.maps[spec.kind][key], str(value), self.props(spec.kind)) if value else None
            external_id = found.id if found else None
        if external_id:
            self.adapter.update(spec.kind, external_id, properties)
        else:
            external_id, operation = self.adapter.create(spec.kind, properties), "created"
        self._mark(spec.kind, row, external_id)
        return operation

    def _guard(self, spec: Spec, local_id: uuid.UUID | None, external_id: str | None, direction: str, action: Any) -> str | None:
        """One bad record is logged and skipped; provider-wide failures stop the run."""
        self.counts["processed"] += 1
        error = None
        try:
            with self.db.begin_nested():
                operation = action()
        except IntegrationError as exc:
            if exc.retryable or exc.code == "crm_auth_failed":
                raise
            operation, error = "failed", exc.message
        except (SQLAlchemyError, ValueError, KeyError) as exc:
            operation, error = "failed", f"{type(exc).__name__}: record could not be saved"
        self.counts[operation or "skipped"] += 1
        if operation:
            self.db.add(CrmSyncLog(workspace_id=self.ws.id, run_id=self.run_id, mode=self.adapter.mode, direction=direction,
                                   object_type="leads" if spec.model is Lead else spec.kind, local_id=local_id,
                                   external_id=external_id, operation=operation, error=error))
        return operation


def push_lead(db: Session, workspace: Workspace, lead: Lead, *, approved: bool, note: str | None = None) -> dict[str, Any]:
    """Write one lead to the CRM. Needs either human approval or the workspace write setting."""
    sync = CrmSync(db, workspace)
    if not approved and not sync.config["write_enabled"]:
        raise Forbidden("CRM writes are disabled. An administrator can enable them on the CRM page.")
    operation = sync.push(SPECS[2], lead)
    if operation == "failed":
        raise IntegrationError("The CRM rejected this lead. See the CRM sync log for details.", provider="hubspot")
    log_activity(db, workspace.id, "crm_sync", f"Lead synced to {'HubSpot' if sync.live else 'the demo CRM'}",
                 lead_id=lead.id, account_id=lead.account_id, description=note)
    return {"operation": operation or "unchanged", "mode": sync.adapter.mode, "external_id": lead.external_crm_id}


def retry_failed(db: Session, workspace: Workspace) -> dict[str, int]:
    """Replay unresolved failures one by one."""
    sync = CrmSync(db, workspace)
    logs = db.scalars(select(CrmSyncLog).where(CrmSyncLog.workspace_id == workspace.id, CrmSyncLog.operation == "failed",
                                               CrmSyncLog.resolved_at.is_(None)).limit(200)).all()
    done = 0
    for entry in logs:
        spec = SPECS[2] if entry.object_type == "leads" else next(s for s in SPECS if s.kind == entry.object_type)
        operation: str | None = "failed"
        if entry.direction == "push" and sync.config["write_enabled"]:
            row = db.scalar(select(spec.model).where(spec.model.workspace_id == workspace.id, spec.model.id == entry.local_id))
            operation = sync.push(spec, row) if row else None
        elif entry.direction == "pull" and entry.external_id:
            record = sync.adapter.get(spec.kind, entry.external_id, sync.props(spec.kind))
            operation = sync._guard(spec, None, entry.external_id, "pull", lambda r=record, s=spec: sync._pull(s, r)) if record else None
        entry.attempts += 1
        if operation != "failed":
            entry.resolved_at = datetime.now(UTC)
            done += 1
    db.commit()
    return {"retried": len(logs), "resolved": done}
