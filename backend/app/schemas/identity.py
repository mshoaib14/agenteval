import uuid
from datetime import datetime
from typing import Literal

from pydantic import EmailStr, Field, field_validator

from app.schemas.common import Name, Out, Schema

RoleName = Literal["owner", "admin", "developer", "viewer"]
ScopeName = Literal["read", "evaluate", "write"]


class RegisterIn(Schema):
    email: EmailStr
    name: Name
    password: str = Field(min_length=10, max_length=200)
    # Joins an existing organization instead of starting without one.
    invitation_token: str | None = None

    @field_validator("password")
    @classmethod
    def _not_trivial(cls, value: str) -> str:
        if len(set(value)) < 5:
            raise ValueError("Use at least 5 different characters")
        return value


class LoginIn(Schema):
    email: EmailStr
    password: str = Field(max_length=200)


class PasswordChange(Schema):
    current_password: str = Field(max_length=200)
    new_password: str = Field(min_length=10, max_length=200)


class ProfileUpdate(Schema):
    name: Name


class UserOut(Out):
    id: uuid.UUID
    email: str
    name: str
    is_demo: bool


class OrganizationOut(Out):
    id: uuid.UUID
    name: str
    slug: str
    is_demo: bool
    plan: str
    monthly_case_quota: int | None
    created_at: datetime


class MembershipOut(Out):
    organization: OrganizationOut
    role: RoleName


class SessionOut(Out):
    access_token: str
    token_type: Literal["bearer"] = "bearer"  # noqa: S105
    expires_in: int
    user: UserOut
    memberships: list[MembershipOut]


class OrganizationIn(Schema):
    name: Name


class MemberOut(Out):
    id: uuid.UUID
    user: UserOut
    role: RoleName
    created_at: datetime


class RoleUpdate(Schema):
    role: RoleName


class InvitationIn(Schema):
    email: EmailStr
    role: Literal["admin", "developer", "viewer"]


class InvitationOut(Out):
    id: uuid.UUID
    email: str
    role: str
    expires_at: datetime
    created_at: datetime


class InvitationCreated(InvitationOut):
    # Shown once. AgentEval does not send email; share the link yourself.
    accept_url: str


class InvitationPreview(Out):
    organization_name: str
    email: str
    role: str


class ApiKeyIn(Schema):
    name: Name
    scopes: list[ScopeName] = Field(min_length=1)
    expires_in_days: int | None = Field(default=None, ge=1, le=365)


class ApiKeyOut(Out):
    id: uuid.UUID
    name: str
    prefix: str
    scopes: list[str]
    created_at: datetime
    expires_at: datetime | None
    last_used_at: datetime | None
    revoked_at: datetime | None


class ApiKeyCreated(ApiKeyOut):
    # Shown once; only a hash is stored.
    key: str


class AuditEventOut(Out):
    id: uuid.UUID
    actor_label: str
    action: str
    target_type: str
    target_id: str | None
    target_label: str | None
    details: dict[str, object]
    ip_address: str | None
    created_at: datetime


class UsageOut(Out):
    plan: str
    monthly_case_quota: int | None
    cases_this_month: int
    runs_this_month: int
    tokens_this_month: int
    estimated_cost_this_month: float
    members: int
    projects: int
    billing_provider: None = None
