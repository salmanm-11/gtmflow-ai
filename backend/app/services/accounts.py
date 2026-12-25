"""Users, workspaces and sessions."""

import re
import secrets
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.security import new_session_token
from app.models import DataSource, RoutingRule, User, UserSession, Workspace, WorkspaceMember
from app.services.crm import get_integration
from app.services.routing import DEFAULT_RULES


def create_workspace(db: Session, name: str, *, slug: str | None = None, is_demo: bool = False) -> Workspace:
    base = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:60] or "workspace"
    slug = slug or base
    while db.scalar(select(Workspace.id).where(Workspace.slug == slug)):
        slug = f"{base}-{secrets.token_hex(3)}"
    workspace = Workspace(id=uuid.uuid4(), name=name, slug=slug, is_demo=is_demo, settings={})
    db.add(workspace)
    db.flush()
    db.add_all(RoutingRule(workspace_id=workspace.id, **rule) for rule in DEFAULT_RULES)
    db.add_all([DataSource(workspace_id=workspace.id, name="CSV upload", type="csv"),
                DataSource(workspace_id=workspace.id, name="JSON upload", type="json"),
                DataSource(workspace_id=workspace.id, name="Lead webhook", type="webhook"),
                DataSource(workspace_id=workspace.id, name="HubSpot CRM", type="hubspot")])
    get_integration(db, workspace.id)
    return workspace


def add_member(db: Session, workspace: Workspace, user: User, role: str, **options: object) -> WorkspaceMember:
    member = WorkspaceMember(workspace_id=workspace.id, user_id=user.id, role=role, **options)
    db.add(member)
    db.flush()
    return member


def open_session(db: Session, user: User, workspace_id: uuid.UUID) -> str:
    token, token_hash = new_session_token()
    db.add(UserSession(user_id=user.id, workspace_id=workspace_id, token_hash=token_hash,
                       expires_at=datetime.now(UTC) + timedelta(hours=get_settings().session_ttl_hours)))
    return token
