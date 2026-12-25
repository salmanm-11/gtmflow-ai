import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy import delete, select

from app.api.deps import COOKIE, PERMISSIONS, Context, Ctx, Db, require
from app.core.config import get_settings
from app.core.errors import Conflict, Forbidden, Invalid, NotFound, RateLimited, Unauthorized
from app.core.security import hash_password, verify_password
from app.models import User, UserSession, Workspace, WorkspaceMember
from app.schemas.auth import (
    LoginIn,
    MemberIn,
    MemberOut,
    MemberPatch,
    MeOut,
    PasswordIn,
    ProfileIn,
    RegisterIn,
    SessionOut,
    UserOut,
    WorkspaceOut,
)
from app.schemas.common import In, Message, Name
from app.services.accounts import add_member, create_workspace, open_session
from app.services.ai import is_live
from app.services.audit import audit
from app.utils.cache import hit_rate_limit

router = APIRouter(tags=["Authentication"])
Admin = Annotated[Ctx, Depends(require("workspace:manage"))]


def _limit(request: Request, email: str) -> None:
    limit, ip = get_settings().login_rate_limit_per_minute, request.client.host if request.client else "unknown"
    email = email.lower()
    # The per-account limit still holds when an attacker rotates or fakes addresses.
    if any([hit_rate_limit(f"login:{ip}:{email}", limit), hit_rate_limit(f"login-ip:{ip}", limit * 5),
            hit_rate_limit(f"login-account:{email}", limit * 5)]):
        raise RateLimited("Too many attempts. Wait a minute and try again.")


def _me(db: Db, user: User, workspace: Workspace, role: str) -> dict:
    spaces = db.scalars(select(Workspace).join(WorkspaceMember, WorkspaceMember.workspace_id == Workspace.id)
                        .where(WorkspaceMember.user_id == user.id).order_by(Workspace.name)).all()
    live = is_live(workspace)
    return {"user": user, "workspace": workspace, "workspaces": spaces, "role": role, "mode": "live" if live else "demo",
            "permissions": sorted(p for p, roles in PERMISSIONS.items() if role in roles),
            "ai_provider": f"Gemini ({get_settings().gemini_model})" if live else "Simulated AI"}


def _sign_in(db: Db, response: Response, user: User, member: WorkspaceMember, workspace: Workspace) -> dict:
    token = open_session(db, user, workspace.id)
    db.commit()
    s = get_settings()
    response.set_cookie(COOKIE, token, max_age=s.session_ttl_hours * 3600, httponly=True, secure=s.cookie_secure, samesite="lax", path="/")
    return _me(db, user, workspace, member.role) | {"token": token}


@router.post("/auth/register", status_code=201, response_model=SessionOut)
def register(body: RegisterIn, request: Request, response: Response, db: Db):
    if not get_settings().allow_registration:
        raise Forbidden("Registration is disabled on this deployment")
    _limit(request, body.email)
    if db.scalar(select(User.id).where(User.email == body.email.lower())):
        raise Conflict("An account with this email already exists", code="email_taken")
    user = User(id=uuid.uuid4(), email=body.email.lower(), full_name=body.full_name, password_hash=hash_password(body.password))
    db.add(user)
    workspace = create_workspace(db, body.workspace_name)
    member = add_member(db, workspace, user, "admin")
    audit(db, workspace.id, user.id, "auth.register", "user", user.id)
    return _sign_in(db, response, user, member, workspace)


@router.post("/auth/login", response_model=SessionOut)
def login(body: LoginIn, request: Request, response: Response, db: Db):
    _limit(request, body.email)
    user = db.scalar(select(User).where(User.email == body.email.lower()))
    if not verify_password(body.password, user.password_hash if user else None) or not user or not user.is_active:
        raise Unauthorized("Email or password is incorrect", code="invalid_credentials")
    member = db.scalar(select(WorkspaceMember).where(WorkspaceMember.user_id == user.id).order_by(WorkspaceMember.created_at).limit(1))
    if not member:
        raise Forbidden("This account does not belong to a workspace")
    audit(db, member.workspace_id, user.id, "auth.login", "user", user.id)
    return _sign_in(db, response, user, member, member.workspace)


@router.post("/auth/logout", response_model=Message)
def logout(ctx: Context, response: Response):
    ctx.db.delete(ctx.session)
    ctx.db.commit()
    response.delete_cookie(COOKIE, path="/")
    return {"message": "Signed out"}


@router.get("/auth/me", response_model=MeOut)
def me(ctx: Context):
    return _me(ctx.db, ctx.user, ctx.workspace, ctx.member.role)


@router.patch("/auth/me", response_model=UserOut)
def update_profile(body: ProfileIn, ctx: Context):
    for key, value in body.model_dump(exclude_unset=True).items():
        if value is not None or key == "job_title":
            setattr(ctx.user, key, value)
    ctx.db.commit()
    return ctx.user


@router.post("/auth/password", response_model=Message)
def change_password(body: PasswordIn, ctx: Context):
    if ctx.workspace.is_demo:
        raise Forbidden("Passwords of shared demo accounts cannot be changed")
    if not verify_password(body.current_password, ctx.user.password_hash):
        raise Invalid("The current password is incorrect")
    ctx.user.password_hash = hash_password(body.new_password)
    ctx.db.execute(delete(UserSession).where(UserSession.user_id == ctx.user.id, UserSession.id != ctx.session.id))
    audit(ctx.db, ctx.ws, ctx.user.id, "auth.password_changed", "user", ctx.user.id)
    ctx.db.commit()
    return {"message": "Password changed. Other sessions were signed out."}


class WorkspaceIn(In):
    name: Name


@router.post("/workspaces", status_code=201, response_model=WorkspaceOut)
def new_workspace(body: WorkspaceIn, ctx: Context):
    if ctx.workspace.is_demo:
        raise Forbidden("Shared demo accounts cannot create workspaces. Register your own account.")
    workspace = create_workspace(ctx.db, body.name)
    add_member(ctx.db, workspace, ctx.user, "admin")
    ctx.db.commit()
    return workspace


@router.post("/workspaces/{workspace_id}/switch", response_model=MeOut)
def switch_workspace(workspace_id: uuid.UUID, ctx: Context):
    member = ctx.db.scalar(select(WorkspaceMember).where(
        WorkspaceMember.user_id == ctx.user.id, WorkspaceMember.workspace_id == workspace_id))
    if not member:
        raise NotFound("Workspace not found")
    ctx.session.workspace_id = workspace_id
    ctx.db.commit()
    return _me(ctx.db, ctx.user, member.workspace, member.role)


@router.get("/members", response_model=list[MemberOut], tags=["Workspace"])
def members(ctx: Context):
    return ctx.db.scalars(select(WorkspaceMember).join(User).where(WorkspaceMember.workspace_id == ctx.ws).order_by(User.full_name)).all()


@router.post("/members", status_code=201, response_model=MemberOut, tags=["Workspace"])
def invite(body: MemberIn, ctx: Admin):
    """Create a user with a starting password. Existing users must be added by the operator."""
    if ctx.db.scalar(select(User.id).where(User.email == body.email.lower())):
        raise Conflict("An account with this email already exists", code="email_taken")
    user = User(id=uuid.uuid4(), email=body.email.lower(), full_name=body.full_name, password_hash=hash_password(body.password))
    ctx.db.add(user)
    ctx.db.flush()
    member = add_member(ctx.db, ctx.workspace, user, body.role)
    audit(ctx.db, ctx.ws, ctx.user.id, "member.created", "member", member.id, role=body.role)
    ctx.db.commit()
    return member


def _keep_an_admin(ctx: Ctx, member: WorkspaceMember) -> None:
    others = ctx.db.scalar(select(WorkspaceMember.id).where(
        WorkspaceMember.workspace_id == ctx.ws, WorkspaceMember.role == "admin", WorkspaceMember.id != member.id).limit(1))
    if member.role == "admin" and not others:
        raise Conflict("The workspace needs at least one administrator")


@router.patch("/members/{member_id}", response_model=MemberOut, tags=["Workspace"])
def update_member(member_id: uuid.UUID, body: MemberPatch, ctx: Admin):
    member = ctx.get(WorkspaceMember, member_id, "Member")
    data = {k: v for k, v in body.model_dump(exclude_unset=True).items() if v is not None}
    if data.get("role", "admin") != "admin":
        _keep_an_admin(ctx, member)
    for key, value in data.items():
        setattr(member, key, value)
    audit(ctx.db, ctx.ws, ctx.user.id, "member.updated", "member", member.id, fields=sorted(data))
    ctx.db.commit()
    return member


@router.delete("/members/{member_id}", status_code=204, tags=["Workspace"])
def remove_member(member_id: uuid.UUID, ctx: Admin):
    member = ctx.get(WorkspaceMember, member_id, "Member")
    _keep_an_admin(ctx, member)
    ctx.db.execute(delete(UserSession).where(UserSession.user_id == member.user_id, UserSession.workspace_id == ctx.ws))
    ctx.db.delete(member)
    audit(ctx.db, ctx.ws, ctx.user.id, "member.removed", "member", member_id)
    ctx.db.commit()

