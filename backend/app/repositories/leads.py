"""Lead queries shared by the list, export and search endpoints."""

import uuid
from datetime import UTC, date, datetime, time, timedelta
from typing import Annotated, Any, Literal

from fastapi import Query
from pydantic import BaseModel
from sqlalchemy import Select, false, or_, select

from app.models import Lead


def like(term: str) -> str:
    escaped = term.strip().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


class LeadFilter(BaseModel):
    q: Annotated[str | None, Query(max_length=100)] = None
    status: str | None = None
    source: str | None = None
    industry: str | None = None
    company_size: str | None = None
    location: str | None = None
    classification: str | None = None
    assigned_to: str | None = None  # a user id, or "none"
    min_score: Annotated[int | None, Query(ge=0, le=100)] = None
    max_score: Annotated[int | None, Query(ge=0, le=100)] = None
    created_from: date | None = None
    created_to: date | None = None
    sort: Literal["created_at", "updated_at", "score", "first_name", "company_name", "last_activity_at", "status"] = "created_at"
    order: Literal["asc", "desc"] = "desc"


def lead_query(ws: uuid.UUID, f: LeadFilter) -> Select[Any]:
    query = select(Lead).where(Lead.workspace_id == ws)
    if f.q:
        for word in f.q.split()[:5]:
            term = like(word)
            query = query.where(or_(Lead.first_name.ilike(term), Lead.last_name.ilike(term), Lead.email.ilike(term),
                                    Lead.company_name.ilike(term), Lead.job_title.ilike(term)))
    for name in ("status", "source", "industry", "company_size", "location", "classification"):
        if value := getattr(f, name):
            query = query.where(getattr(Lead, name) == value)
    if f.assigned_to == "none":
        query = query.where(Lead.assigned_to_id.is_(None))
    elif f.assigned_to:
        try:
            query = query.where(Lead.assigned_to_id == uuid.UUID(f.assigned_to))
        except ValueError:
            query = query.where(false())
    if f.min_score is not None:
        query = query.where(Lead.score >= f.min_score)
    if f.max_score is not None:
        query = query.where(Lead.score <= f.max_score)
    if f.created_from:
        query = query.where(Lead.created_at >= datetime.combine(f.created_from, time(), UTC))
    if f.created_to:
        query = query.where(Lead.created_at < datetime.combine(f.created_to + timedelta(days=1), time(), UTC))
    column = getattr(Lead, f.sort)
    ordering = column.asc() if f.order == "asc" else column.desc()
    return query.order_by(ordering.nulls_last(), Lead.id)
