import uuid
from typing import Annotated

from pydantic import EmailStr, Field

from app.core.constants import INDUSTRIES, ROLES
from app.schemas.common import In, Name, Out, Short, one_of

Password = Annotated[str, Field(min_length=10, max_length=128)]
Role = Annotated[str, one_of(ROLES)]


class RegisterIn(In):
    full_name: Name
    email: EmailStr
    password: Password
    workspace_name: Name
    model_config = In.model_config | {"json_schema_extra": {"example": {
        "full_name": "Priya Sharma", "email": "priya@acme.example.com", "password": "a-long-passphrase", "workspace_name": "Acme Sales"}}}


class LoginIn(In):
    email: EmailStr
    password: Annotated[str, Field(max_length=128)]


class UserOut(Out):
    id: uuid.UUID
    email: str
    full_name: str
    job_title: str | None
    timezone: str


class WorkspaceOut(Out):
    id: uuid.UUID
    name: str
    slug: str
    is_demo: bool


class MeOut(Out):
    user: UserOut
    workspace: WorkspaceOut
    workspaces: list[WorkspaceOut]
    role: str
    permissions: list[str]
    mode: str
    ai_provider: str


class SessionOut(MeOut):
    token: str


class ProfileIn(In):
    full_name: Name | None = None
    job_title: Short | None = None
    timezone: Annotated[str, Field(max_length=64)] | None = None


class PasswordIn(In):
    current_password: Annotated[str, Field(max_length=128)]
    new_password: Password


class MemberIn(In):
    full_name: Name
    email: EmailStr
    password: Password
    role: Role


class MemberPatch(In):
    role: Role | None = None
    territories: list[Name] | None = None
    industries: list[Annotated[str, one_of(INDUSTRIES)]] | None = None
    capacity: Annotated[int, Field(ge=1, le=100_000)] | None = None
    is_available: bool | None = None
    receives_leads: bool | None = None


class MemberOut(Out):
    id: uuid.UUID
    user: UserOut
    role: str
    territories: list[str]
    industries: list[str]
    capacity: int
    is_available: bool
    receives_leads: bool
