"""Request context: who is calling, in which workspace, and what they may do."""

import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Annotated, Any, TypeVar

from fastapi import Depends, Query, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import Forbidden, NotFound, RateLimited, Unauthorized
from app.core.security import hash_token
from app.database.session import get_db
from app.models import User, UserSession, Workspace, WorkspaceMember
from app.utils.cache import hit_rate_limit

COOKIE = "gtmflow_session"
SAFE_METHODS = ("GET", "HEAD", "OPTIONS")
ALL = {"admin", "sales_manager", "account_executive", "bdr"}
MANAGERS = {"admin", "sales_manager"}
PERMISSIONS: dict[str, set[str]] = {
    "leads:write": ALL, "leads:delete": ALL - {"bdr"}, "leads:assign": MANAGERS, "deals:write": ALL - {"bdr"},
    "ai:use": ALL, "ai:approve": ALL - {"bdr"}, "crm:write": ALL - {"bdr"}, "pipelines:run": MANAGERS,
    "automations:write": MANAGERS, "scoring:configure": MANAGERS, "routing:configure": MANAGERS,
    "integrations:manage": {"admin"}, "workspace:manage": {"admin"}, "monitoring:operate": MANAGERS,
}

Db = Annotated[Session, Depends(get_db)]
M = TypeVar("M")


@dataclass
class Ctx:
    db: Session
    user: User
    workspace: Workspace
    member: WorkspaceMember
    session: UserSession

    @property
    def ws(self) -> uuid.UUID:
        return self.workspace.id

    def get(self, model: type[M], row_id: uuid.UUID, label: str | None = None) -> M:
        """Tenant-safe lookup: rows of other workspaces look exactly like missing rows."""
        m: Any = model
        row = self.db.scalar(select(m).where(m.id == row_id, m.workspace_id == self.ws))
        if row is None:
            raise NotFound(f"{label or m.__name__} not found")
        return row

    def optional(self, model: type[M], row_id: uuid.UUID | None, label: str | None = None) -> M | None:
        return self.get(model, row_id, label) if row_id else None


def get_ctx(request: Request, db: Db) -> Ctx:
    header = request.headers.get("authorization", "")
    token = header[7:] if header.lower().startswith("bearer ") else None
    if token is None:
        token = request.cookies.get(COOKIE)
        # Browsers cannot add this header cross-site without a CORS preflight, which blocks CSRF.
        if token and request.method not in SAFE_METHODS and request.headers.get("x-requested-with") != "gtmflow":
            raise Forbidden("Missing X-Requested-With header", code="csrf_failed")
    if not token:
        raise Unauthorized("Sign in to continue")
    session = db.scalar(select(UserSession).where(
        UserSession.token_hash == hash_token(token), UserSession.expires_at > datetime.now(UTC)))
    if not session:
        raise Unauthorized("Your session has expired. Sign in again.", code="session_expired")
    member = db.scalar(select(WorkspaceMember).where(
        WorkspaceMember.user_id == session.user_id, WorkspaceMember.workspace_id == session.workspace_id))
    if not member or not member.user.is_active:
        raise Unauthorized("You no longer have access to this workspace")
    return Ctx(db, member.user, member.workspace, member, session)


Context = Annotated[Ctx, Depends(get_ctx)]


def require(permission: str) -> Callable[[Ctx], Ctx]:
    def guard(ctx: Context) -> Ctx:
        if ctx.member.role not in PERMISSIONS[permission]:
            raise Forbidden("Your role does not allow this action")
        return ctx

    return guard


def ai_limited(ctx: Annotated[Ctx, Depends(require("ai:use"))]) -> Ctx:
    if hit_rate_limit(f"ai:{ctx.user.id}", 30):
        raise RateLimited("Too many AI requests. Wait a minute and try again.")
    return ctx


@dataclass
class Page:
    page: Annotated[int, Query(ge=1, le=100_000)] = 1
    page_size: Annotated[int, Query(ge=1, le=200)] = 25

    def paginate(self, db: Session, query: Any) -> dict[str, Any]:
        from sqlalchemy import func

        total = db.scalar(select(func.count()).select_from(query.order_by(None).subquery())) or 0
        items = db.scalars(query.limit(self.page_size).offset((self.page - 1) * self.page_size)).unique().all()
        return {"items": items, "total": total, "page": self.page, "page_size": self.page_size}


Paging = Annotated[Page, Depends()]
