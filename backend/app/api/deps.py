"""Authentication, organization context and permissions for request handlers."""

import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from enum import StrEnum
from typing import Annotated, Any

import structlog
from fastapi import Depends, Header, Query, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import joinedload

from app.core.config import get_settings
from app.core.exceptions import ForbiddenError, UnauthorizedError
from app.core.security import API_KEY_PREFIX, decode_access_token, hash_token
from app.db.session import get_session
from app.models import ApiKey, Membership, Organization, RefreshSession, User
from app.models.enums import Role
from app.repositories.tenant import TenantRepository
from app.services import audit


class Permission(StrEnum):
    READ = "read"
    EVALUATE = "evaluate"
    WRITE = "write"
    ADMIN = "admin"
    OWNER = "owner"


ROLE_PERMISSIONS: dict[str, frozenset[Permission]] = {
    Role.VIEWER: frozenset({Permission.READ}),
    Role.DEVELOPER: frozenset({Permission.READ, Permission.EVALUATE, Permission.WRITE}),
    Role.ADMIN: frozenset({Permission.READ, Permission.EVALUATE, Permission.WRITE, Permission.ADMIN}),
    Role.OWNER: frozenset(Permission),
}
# API keys can never administer an organization, whatever the role of the person who made them.
API_KEY_SCOPES = (Permission.READ, Permission.EVALUATE, Permission.WRITE)

Session = Annotated[AsyncSession, Depends(get_session)]


def client_ip(request: Request) -> str | None:
    if get_settings().trust_proxy_headers and (forwarded := request.headers.get("x-forwarded-for")):
        # The last entry is the one added by our own proxy; earlier ones can be forged.
        return forwarded.split(",")[-1].strip()
    return request.client.host if request.client else None


@dataclass(slots=True)
class Context:
    """Who is calling, for which organization, and what they may do."""

    session: AsyncSession
    organization: Organization
    permissions: frozenset[Permission]
    user: User | None
    api_key: ApiKey | None
    role: str | None
    ip: str | None

    @property
    def org_id(self) -> uuid.UUID:
        return self.organization.id

    @property
    def user_id(self) -> uuid.UUID | None:
        return self.user.id if self.user else None

    @property
    def repo(self) -> TenantRepository:
        return TenantRepository(self.session, self.organization.id)

    def audit(self, action: str, target_type: str, target: Any = None, **details: Any) -> None:
        audit.record(
            self.session,
            organization_id=self.org_id,
            actor_user_id=self.user_id,
            actor_label=self.user.email if self.user else f"API key {self.api_key.name if self.api_key else ''}",
            action=action,
            target_type=target_type,
            target_id=getattr(target, "id", None),
            target_label=getattr(target, "name", None) or getattr(target, "label", None),
            details=details,
            ip_address=self.ip,
        )


def _bearer(authorization: str | None) -> str:
    scheme, _, token = (authorization or "").partition(" ")
    if scheme.lower() != "bearer" or not token:
        raise UnauthorizedError("Sign in or send an API key as a bearer token.")
    return token.strip()


async def current_user(session: Session, authorization: Annotated[str | None, Header()] = None) -> User:
    token = _bearer(authorization)
    if token.startswith(API_KEY_PREFIX):
        raise ForbiddenError("API keys cannot use this endpoint.")
    user_id, family_id = decode_access_token(token)
    # Signing out revokes the family, which ends access at once instead of when the token expires.
    revoked = await session.scalar(
        select(RefreshSession.id)
        .where(RefreshSession.family_id == family_id, RefreshSession.revoked_at.is_not(None))
        .limit(1)
    )
    user = await session.get(User, user_id)
    if revoked or user is None or not user.is_active:
        raise UnauthorizedError("Your session has ended. Sign in again.", code="session_ended")
    return user


CurrentUser = Annotated[User, Depends(current_user)]


async def _context(
    request: Request,
    session: Session,
    authorization: Annotated[str | None, Header()] = None,
    x_organization_id: Annotated[uuid.UUID | None, Header(description="Required with user tokens.")] = None,
) -> Context:
    token = _bearer(authorization)
    if token.startswith(API_KEY_PREFIX):
        return await _api_key_context(request, session, token, x_organization_id)
    user = await current_user(session, authorization)
    if x_organization_id is None:
        raise ForbiddenError("Send the X-Organization-Id header.", code="organization_required")
    membership = await session.scalar(
        select(Membership)
        .where(Membership.user_id == user.id, Membership.organization_id == x_organization_id)
        .options(joinedload(Membership.organization))
    )
    if membership is None:
        raise ForbiddenError("You are not a member of this organization.", code="not_a_member")
    structlog.contextvars.bind_contextvars(organization_id=str(x_organization_id), user_id=str(user.id))
    return Context(
        session=session,
        organization=membership.organization,
        permissions=ROLE_PERMISSIONS[membership.role],
        user=user,
        api_key=None,
        role=membership.role,
        ip=client_ip(request),
    )


async def _api_key_context(
    request: Request, session: AsyncSession, token: str, organization_id: uuid.UUID | None
) -> Context:
    now = datetime.now(UTC)
    key = await session.scalar(select(ApiKey).where(ApiKey.key_hash == hash_token(token)))
    if key is None or key.revoked_at or (key.expires_at and key.expires_at <= now):
        raise UnauthorizedError("This API key is invalid, expired or revoked.", code="invalid_api_key")
    if organization_id and organization_id != key.organization_id:
        raise ForbiddenError("This API key belongs to another organization.")
    organization = await session.get_one(Organization, key.organization_id)
    if key.last_used_at is None or (now - key.last_used_at).total_seconds() > 60:
        key.last_used_at = now
        await session.commit()
    structlog.contextvars.bind_contextvars(organization_id=str(key.organization_id), api_key=key.prefix)
    return Context(
        session=session,
        organization=organization,
        permissions=frozenset(Permission(scope) for scope in key.scopes),
        user=None,
        api_key=key,
        role=None,
        ip=client_ip(request),
    )


def require(permission: Permission) -> Callable[..., Awaitable[Context]]:
    async def dependency(context: Annotated[Context, Depends(_context)]) -> Context:
        if permission not in context.permissions:
            subject = f"The {context.role} role" if context.role else "This API key"
            raise ForbiddenError(f"{subject} does not have the {permission} permission.")
        return context

    return dependency


ReadCtx = Annotated[Context, Depends(require(Permission.READ))]
EvaluateCtx = Annotated[Context, Depends(require(Permission.EVALUATE))]
WriteCtx = Annotated[Context, Depends(require(Permission.WRITE))]
AdminCtx = Annotated[Context, Depends(require(Permission.ADMIN))]
OwnerCtx = Annotated[Context, Depends(require(Permission.OWNER))]


@dataclass(slots=True)
class Pagination:
    limit: Annotated[int, Query(ge=1, le=200)] = 25
    offset: Annotated[int, Query(ge=0)] = 0


Paging = Annotated[Pagination, Depends()]
