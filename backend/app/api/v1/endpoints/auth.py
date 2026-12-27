from typing import Annotated

from fastapi import APIRouter, Cookie, Header, Response
from sqlalchemy import select

from app.api.deps import CurrentUser, Session
from app.core.config import get_settings
from app.core.exceptions import ForbiddenError, UnauthorizedError
from app.core.security import hash_password, hash_token, verify_password
from app.models import Membership, Organization, RefreshSession, User
from app.schemas.common import Message
from app.schemas.identity import (
    InvitationPreview,
    LoginIn,
    MembershipOut,
    PasswordChange,
    ProfileUpdate,
    RegisterIn,
    SessionOut,
    UserOut,
)
from app.services import auth as service

router = APIRouter(prefix="/auth", tags=["Authentication"])
COOKIE = "agenteval_refresh"
UserAgent = Annotated[str | None, Header()]
RefreshCookie = Annotated[str | None, Cookie(alias=COOKIE)]


async def _respond(session: Session, issued: service.IssuedSession, response: Response) -> SessionOut:
    settings = get_settings()
    memberships = await service.memberships_of(session, issued.user.id)
    await session.commit()
    response.set_cookie(
        COOKIE,
        issued.refresh_token,
        max_age=settings.refresh_token_ttl_days * 86400,
        httponly=True,
        secure=settings.cookie_secure,
        samesite="strict",
        path="/api/v1/auth",
    )
    response.headers["Cache-Control"] = "no-store"
    return SessionOut(
        access_token=issued.access_token,
        expires_in=issued.expires_in,
        user=UserOut.model_validate(issued.user),
        memberships=[MembershipOut.model_validate(item) for item in memberships],
    )


@router.post("/register", status_code=201)
async def register(body: RegisterIn, session: Session, response: Response, user_agent: UserAgent = None) -> SessionOut:
    if not get_settings().registration_enabled and not body.invitation_token:
        raise ForbiddenError("Registration is by invitation on this deployment.", code="registration_closed")
    user = await service.register(session, **body.model_dump())
    return await _respond(session, await service.start_session(session, user, user_agent), response)


@router.post("/login")
async def login(body: LoginIn, session: Session, response: Response, user_agent: UserAgent = None) -> SessionOut:
    user = await service.authenticate(session, body.email, body.password)
    return await _respond(session, await service.start_session(session, user, user_agent), response)


@router.post("/demo", summary="Sign in to the shared demo workspace")
async def demo(session: Session, response: Response, user_agent: UserAgent = None) -> SessionOut:
    user = None
    if get_settings().demo_mode:
        user = await session.scalar(
            select(User)
            .join(Membership, Membership.user_id == User.id)
            .join(Organization, Organization.id == Membership.organization_id)
            .where(User.is_demo.is_(True), Organization.is_demo.is_(True))
        )
    if user is None:
        raise ForbiddenError("The demo workspace is not available on this deployment.", code="demo_unavailable")
    return await _respond(session, await service.start_session(session, user, user_agent), response)


@router.post("/refresh", summary="Rotate the refresh cookie and get a new access token")
async def refresh(
    session: Session, response: Response, token: RefreshCookie = None, user_agent: UserAgent = None
) -> SessionOut:
    return await _respond(session, await service.rotate_session(session, token, user_agent), response)


@router.post("/logout")
async def logout(session: Session, response: Response, token: RefreshCookie = None) -> Message:
    if token:
        family = await session.scalar(
            select(RefreshSession.family_id).where(RefreshSession.token_hash == hash_token(token))
        )
        if family:
            await service.revoke_family(session, family)
            await session.commit()
    response.delete_cookie(COOKIE, path="/api/v1/auth")
    return Message(message="Signed out.")


@router.get("/me")
async def me(user: CurrentUser) -> UserOut:
    return UserOut.model_validate(user)


@router.patch("/me")
async def update_me(body: ProfileUpdate, user: CurrentUser, session: Session) -> UserOut:
    if user.is_demo:
        raise ForbiddenError("The demo account cannot be changed.")
    user.name = body.name
    await session.commit()
    return UserOut.model_validate(user)


@router.post("/password", summary="Change password and sign out everywhere")
async def change_password(body: PasswordChange, user: CurrentUser, session: Session) -> Message:
    if user.is_demo:
        raise ForbiddenError("The demo account cannot be changed.")
    if not verify_password(body.current_password, user.password_hash):
        raise UnauthorizedError("The current password is incorrect.", code="invalid_credentials")
    user.password_hash = hash_password(body.new_password)
    await service.revoke_all_sessions(session, user.id)
    await session.commit()
    return Message(message="Password changed. Sign in again on your devices.")


@router.get("/invitations/{token}")
async def preview_invitation(token: str, session: Session) -> InvitationPreview:
    invitation = await service.find_invitation(session, token)
    organization = await session.get_one(Organization, invitation.organization_id)
    return InvitationPreview(organization_name=organization.name, email=invitation.email, role=invitation.role)


@router.post("/invitations/{token}/accept")
async def accept_invitation(token: str, user: CurrentUser, session: Session) -> MembershipOut:
    invitation = await service.find_invitation(session, token)
    if invitation.email != user.email:
        raise ForbiddenError(f"This invitation is for {invitation.email}. Sign in with that account.")
    member = await session.scalar(
        select(Membership).where(
            Membership.user_id == user.id, Membership.organization_id == invitation.organization_id
        )
    )
    if member is None:
        service.accept_invitation(session, invitation, user)
        await session.commit()
    organization = await session.get_one(Organization, invitation.organization_id)
    return MembershipOut.model_validate(
        {"organization": organization, "role": member.role if member else invitation.role}
    )
