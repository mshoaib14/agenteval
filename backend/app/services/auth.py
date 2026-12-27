"""Accounts, sessions and organizations."""

import re
import secrets
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import joinedload

from app.core.config import get_settings
from app.core.exceptions import ConflictError, InvalidInputError, UnauthorizedError
from app.core.security import (
    create_access_token,
    hash_password,
    hash_token,
    new_refresh_token,
    verify_password,
)
from app.models import Invitation, Membership, Organization, RefreshSession, User
from app.models.enums import Role

# Two tabs can refresh at the same moment. Within this window a used token is a race, not theft.
REUSE_GRACE = timedelta(seconds=15)


@dataclass(slots=True)
class IssuedSession:
    access_token: str
    expires_in: int
    refresh_token: str
    user: User


async def register(
    session: AsyncSession, *, email: str, name: str, password: str, invitation_token: str | None = None
) -> User:
    email = email.lower()
    invitation = await find_invitation(session, invitation_token) if invitation_token else None
    if invitation and invitation.email != email:
        raise InvalidInputError(f"This invitation is for {invitation.email}.")
    user = User(email=email, name=name, password_hash=hash_password(password))
    session.add(user)
    try:
        await session.flush()
    except IntegrityError as exc:
        raise ConflictError("An account with this email already exists.", code="email_taken") from exc
    if invitation:
        accept_invitation(session, invitation, user)
    return user


async def authenticate(session: AsyncSession, email: str, password: str) -> User:
    user = await session.scalar(select(User).where(User.email == email.lower()))
    if not verify_password(password, user.password_hash if user else None) or user is None or not user.is_active:
        raise UnauthorizedError("The email or password is incorrect.", code="invalid_credentials")
    return user


async def start_session(
    session: AsyncSession, user: User, user_agent: str | None, family_id: uuid.UUID | None = None
) -> IssuedSession:
    refresh_token, family = new_refresh_token(), family_id or uuid.uuid4()
    session.add(
        RefreshSession(
            user_id=user.id,
            family_id=family,
            token_hash=hash_token(refresh_token),
            expires_at=datetime.now(UTC) + timedelta(days=get_settings().refresh_token_ttl_days),
            user_agent=(user_agent or "")[:255] or None,
        )
    )
    if family_id is None:
        user.last_login_at = datetime.now(UTC)
    access_token, ttl = create_access_token(user.id, family)
    return IssuedSession(access_token, ttl, refresh_token, user)


async def rotate_session(session: AsyncSession, token: str | None, user_agent: str | None) -> IssuedSession:
    """Exchange a refresh token for a new one. Reusing an old token ends the whole session family."""
    now = datetime.now(UTC)
    current = await session.scalar(
        select(RefreshSession).where(RefreshSession.token_hash == hash_token(token or "")).with_for_update()
    )
    if current is None or current.revoked_at or current.expires_at <= now:
        raise UnauthorizedError("Sign in to continue.", code="no_session")
    if current.used_at and now - current.used_at > REUSE_GRACE:
        await revoke_family(session, current.family_id)
        await session.commit()
        raise UnauthorizedError("Your session has ended. Sign in again.", code="session_reused")
    user = await session.get(User, current.user_id)
    if user is None or not user.is_active:
        raise UnauthorizedError("Sign in to continue.", code="no_session")
    current.used_at = current.used_at or now
    return await start_session(session, user, user_agent, current.family_id)


async def revoke_family(session: AsyncSession, family_id: uuid.UUID) -> None:
    await session.execute(
        update(RefreshSession)
        .where(RefreshSession.family_id == family_id, RefreshSession.revoked_at.is_(None))
        .values(revoked_at=datetime.now(UTC))
    )


async def revoke_all_sessions(session: AsyncSession, user_id: uuid.UUID) -> None:
    await session.execute(
        update(RefreshSession)
        .where(RefreshSession.user_id == user_id, RefreshSession.revoked_at.is_(None))
        .values(revoked_at=datetime.now(UTC))
    )


async def memberships_of(session: AsyncSession, user_id: uuid.UUID) -> list[Membership]:
    return list(
        await session.scalars(
            select(Membership)
            .where(Membership.user_id == user_id)
            .options(joinedload(Membership.organization))
            .order_by(Membership.created_at)
        )
    )


async def create_organization(session: AsyncSession, name: str, owner: User) -> Membership:
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:60] or "workspace"
    if await session.scalar(select(Organization.id).where(Organization.slug == slug)):
        slug = f"{slug}-{secrets.token_hex(3)}"
    organization = Organization(name=name, slug=slug)
    session.add(organization)
    await session.flush()
    membership = Membership(organization_id=organization.id, user_id=owner.id, role=Role.OWNER)
    membership.organization = organization
    session.add(membership)
    await session.flush()
    return membership


async def find_invitation(session: AsyncSession, token: str) -> Invitation:
    invitation = await session.scalar(select(Invitation).where(Invitation.token_hash == hash_token(token)))
    if invitation is None or invitation.accepted_at or invitation.expires_at <= datetime.now(UTC):
        raise InvalidInputError("This invitation is invalid, used or expired.", code="invitation_invalid")
    return invitation


def accept_invitation(session: AsyncSession, invitation: Invitation, user: User) -> None:
    invitation.accepted_at = datetime.now(UTC)
    session.add(Membership(organization_id=invitation.organization_id, user_id=user.id, role=invitation.role))
