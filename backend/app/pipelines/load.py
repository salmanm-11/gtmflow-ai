"""Load: batched PostgreSQL upserts. The caller owns the transaction."""

import uuid
from collections import defaultdict
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, literal_column, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.models import Account, Lead
from app.pipelines.transform import RowIssue, is_same_person

BATCH = 1000
_LEAD_FIELDS = ("first_name", "last_name", "job_title", "company_name", "phone", "website",
                "industry", "company_size", "location", "annual_revenue_range", "notes")
_ACCOUNT_FILL = ("industry", "company_size", "country", "annual_revenue_range")


@dataclass
class LoadResult:
    inserted_ids: list[uuid.UUID] = field(default_factory=list)
    updated_ids: list[uuid.UUID] = field(default_factory=list)
    unchanged: int = 0
    issues: list[RowIssue] = field(default_factory=list)


# Without this, rows are split into a new statement for every different set of empty fields.
_ONE_BATCH = {"render_nulls": True}


def chunks(items: list[Any], size: int = BATCH) -> Iterator[list[Any]]:
    for start in range(0, len(items), size):
        yield items[start : start + size]


def upsert_accounts(db: Session, ws: uuid.UUID, records: list[dict[str, Any]],
                    synthetic: bool = False) -> dict[str, uuid.UUID]:
    """Resolve companies by domain first, then by normalised name. Returns key -> account id."""
    resolved: dict[str, uuid.UUID] = {}
    with_domain = {r["domain"]: r for r in records if r["domain"]}
    # Adopt an existing name-only account instead of creating a second one for the same company.
    for batch in chunks(list(with_domain.values())):
        names = {r["company_key"]: r["domain"] for r in batch}
        taken = set(db.scalars(select(Account.domain).where(
            Account.workspace_id == ws, Account.domain.in_(names.values()))))
        for account in db.scalars(select(Account).where(
                Account.workspace_id == ws, Account.domain.is_(None),
                Account.normalized_name.in_(names))):
            if (domain := names[account.normalized_name]) not in taken:
                account.domain = domain
                taken.add(domain)
        db.flush()
        stmt = insert(Account)
        stmt = stmt.on_conflict_do_update(
            index_elements=["workspace_id", "domain"],
            set_={f: func.coalesce(getattr(Account, f), stmt.excluded[f]) for f in _ACCOUNT_FILL},
        )
        # Passing rows as parameters lets SQLAlchemy batch them and reuse the compiled statement.
        rows = db.execute(stmt.returning(Account.id, Account.domain), [_account_values(ws, r, synthetic) for r in batch],
                          execution_options=_ONE_BATCH)
        resolved.update({str(domain): account_id for account_id, domain in rows})

    by_name = {r["company_key"]: r for r in records if not r["domain"]}
    for batch in chunks(list(by_name)):
        for account_id, name in db.execute(select(Account.id, Account.normalized_name).where(
                Account.workspace_id == ws, Account.normalized_name.in_(batch))):
            resolved[f"name:{name}"] = account_id
        fresh = [_account_values(ws, by_name[k], synthetic) for k in batch if f"name:{k}" not in resolved]
        if fresh:
            created = db.execute(insert(Account).returning(Account.id, Account.normalized_name), fresh,
                                 execution_options=_ONE_BATCH)
            resolved.update({f"name:{name}": account_id for account_id, name in created})
    return resolved


def _account_values(ws: uuid.UUID, r: dict[str, Any], synthetic: bool) -> dict[str, Any]:
    return {"id": uuid.uuid4(), "workspace_id": ws, "name": r["company_name"],
            "normalized_name": r["company_key"], "domain": r["domain"], "industry": r["industry"],
            "company_size": r["company_size"], "country": r["location"],
            "annual_revenue_range": r["annual_revenue_range"], "is_synthetic": synthetic}


def load_leads(db: Session, ws: uuid.UUID, records: list[dict[str, Any]], *,
               synthetic: bool = False) -> LoadResult:
    """Idempotent: a second run with the same rows reports them as unchanged."""
    result = LoadResult()
    if not records:
        return result
    accounts = upsert_accounts(db, ws, records, synthetic)
    now = datetime.now(UTC)
    for batch in chunks(records):
        for r in batch:
            r["account_id"] = accounts[r["domain"] or f"name:{r['company_key']}"]
        existing = {lead.email: lead for lead in db.scalars(select(Lead).where(
            Lead.workspace_id == ws, Lead.email.in_([r["email"] for r in batch])))}
        people = _people_by_account(db, ws, {r["account_id"] for r in batch})
        writes = []
        for r in batch:
            current = existing.get(r["email"])
            if current is not None:
                if all(not r[f] or r[f] == getattr(current, f) for f in _LEAD_FIELDS):
                    result.unchanged += 1
                    result.issues.append(RowIssue(r["row_number"], "duplicate",
                                                  ["Lead already exists with the same data"], r["raw"]))
                    continue
            elif any(is_same_person(p, r) for p in people[r["account_id"]]):
                result.issues.append(RowIssue(
                    r["row_number"], "possible_duplicate",
                    ["Similar name already exists at this company with another email"], r["raw"]))
                continue
            writes.append(_lead_values(ws, r, now, synthetic))
        if not writes:
            continue
        stmt = insert(Lead)
        updates: dict[str, Any] = {
            f: func.coalesce(func.nullif(stmt.excluded[f], ""), getattr(Lead, f)) for f in _LEAD_FIELDS}
        updates |= {"updated_at": func.now(), "ingested_at": now,
                    "data_quality": func.greatest(Lead.data_quality, stmt.excluded.data_quality),
                    "account_id": func.coalesce(Lead.account_id, stmt.excluded.account_id)}
        # xmax = 0 is true only for rows this statement inserted.
        stmt = stmt.on_conflict_do_update(index_elements=["workspace_id", "email"], set_=updates)
        is_insert: Any = literal_column("(leads.xmax = 0)")
        for row in db.execute(stmt.returning(Lead.id, is_insert), writes, execution_options=_ONE_BATCH):
            (result.inserted_ids if row[1] else result.updated_ids).append(row[0])
    db.expire_all()
    return result


def _people_by_account(db: Session, ws: uuid.UUID, ids: set[uuid.UUID]) -> dict[uuid.UUID, list[dict[str, Any]]]:
    people: dict[uuid.UUID, list[dict[str, Any]]] = defaultdict(list)
    rows = db.execute(select(Lead.account_id, Lead.first_name, Lead.last_name).where(
        Lead.workspace_id == ws, Lead.account_id.in_(ids)))
    for account_id, first, last in rows:
        assert account_id is not None
        people[account_id].append({"first_name": first, "last_name": last})
    return people


def _lead_values(ws: uuid.UUID, r: dict[str, Any], now: datetime, synthetic: bool) -> dict[str, Any]:
    return {"id": uuid.uuid4(), "workspace_id": ws, "email": r["email"], "source": r["source"],
            "source_ref": r["source_ref"], "ingested_at": now, "data_quality": r["data_quality"],
            "account_id": r["account_id"], "status": "new", "is_synthetic": synthetic,
            **{f: r[f] for f in _LEAD_FIELDS}}
