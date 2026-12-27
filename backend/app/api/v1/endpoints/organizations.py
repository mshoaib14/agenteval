import secrets
import uuid
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter
from sqlalchemy import func, select
from sqlalchemy.orm import joinedload

from app.api.deps import AdminCtx, Context, CurrentUser, OwnerCtx, Paging, ReadCtx, Session, WriteCtx
from app.core.config import get_settings
from app.core.exceptions import ConflictError, ForbiddenError
from app.core.security import hash_token
from app.models import AuditEvent, EvaluationRun, Invitation, Membership, Project, User
from app.models.enums import Role
from app.schemas.common import Message, Page
from app.schemas.identity import (
    AuditEventOut,
    InvitationCreated,
    InvitationIn,
    InvitationOut,
    MemberOut,
    MembershipOut,
    OrganizationIn,
    OrganizationOut,
    RoleUpdate,
    UsageOut,
)
from app.services import auth as service
from app.services.demo import reset_demo
from app.services.runs import monthly_cases

router = APIRouter(tags=["Organizations"])


@router.get("/organizations")
async def list_organizations(user: CurrentUser, session: Session) -> list[MembershipOut]:
    return [MembershipOut.model_validate(item) for item in await service.memberships_of(session, user.id)]


@router.post("/organizations", status_code=201)
async def create_organization(body: OrganizationIn, user: CurrentUser, session: Session) -> MembershipOut:
    if user.is_demo:
        raise ForbiddenError("The demo account cannot create workspaces. Register to make your own.")
    membership = await service.create_organization(session, body.name, user)
    result = MembershipOut.model_validate(membership)
    await session.commit()
    return result


@router.get("/organization")
async def get_organization(ctx: ReadCtx) -> OrganizationOut:
    return OrganizationOut.model_validate(ctx.organization)


@router.patch("/organization")
async def update_organization(body: OrganizationIn, ctx: AdminCtx) -> OrganizationOut:
    ctx.organization.name = body.name
    ctx.audit("organization.updated", "organization", ctx.organization)
    await ctx.session.commit()
    return OrganizationOut.model_validate(ctx.organization)


@router.delete("/organization", summary="Delete the organization and everything in it")
async def delete_organization(ctx: OwnerCtx, confirm: str) -> Message:
    if confirm != ctx.organization.name:
        raise ConflictError("Type the organization's exact name to confirm.", code="confirmation_mismatch")
    await ctx.session.delete(ctx.organization)
    await ctx.session.commit()
    return Message(message="Organization deleted.")


@router.get("/organization/usage", summary="Metered usage for the current calendar month")
async def usage(ctx: ReadCtx) -> UsageOut:
    start = datetime.now(UTC).replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    row = (
        await ctx.session.execute(
            select(
                func.count(),
                func.coalesce(func.sum(EvaluationRun.input_tokens + EvaluationRun.output_tokens), 0),
                func.coalesce(func.sum(EvaluationRun.cost_usd), 0.0),
            ).where(
                EvaluationRun.organization_id == ctx.org_id,
                EvaluationRun.created_at >= start,
                # Seeded sample runs were never executed for this workspace.
                EvaluationRun.is_demo.is_(False),
            )
        )
    ).one()
    members = await ctx.session.scalar(select(func.count()).where(Membership.organization_id == ctx.org_id))
    projects = await ctx.session.scalar(select(func.count()).where(Project.organization_id == ctx.org_id))
    return UsageOut(
        plan=ctx.organization.plan,
        monthly_case_quota=ctx.organization.monthly_case_quota,
        cases_this_month=await monthly_cases(ctx.session, ctx.org_id),
        runs_this_month=row[0],
        tokens_this_month=row[1],
        estimated_cost_this_month=row[2],
        members=members or 0,
        projects=projects or 0,
    )


@router.post("/organization/demo/reset", summary="Restore the demo workspace to its seeded state")
async def reset(ctx: WriteCtx) -> Message:
    if not ctx.organization.is_demo:
        raise ForbiddenError("Only the demo workspace can be reset.")
    await reset_demo()
    return Message(message="Demo workspace restored.")


@router.get("/members")
async def list_members(ctx: ReadCtx) -> list[MemberOut]:
    rows = await ctx.session.scalars(
        ctx.repo.select(Membership).options(joinedload(Membership.user)).order_by(Membership.created_at)
    )
    return [MemberOut.model_validate(row) for row in rows]


async def _editable_member(ctx: Context, member_id: uuid.UUID) -> Membership:
    # Locking the owners means two concurrent demotions cannot remove the last one.
    await ctx.session.execute(
        ctx.repo.select(Membership, Membership.role == Role.OWNER).with_for_update().order_by(Membership.id)
    )
    member = await ctx.repo.get(Membership, member_id, joinedload(Membership.user), label="Member")
    if member.role == Role.OWNER:
        if ctx.role != Role.OWNER:
            raise ForbiddenError("Only an owner can change another owner.")
        owners = await ctx.session.scalar(
            select(func.count()).where(Membership.organization_id == ctx.org_id, Membership.role == Role.OWNER)
        )
        if owners == 1:
            raise ConflictError("An organization needs at least one owner. Make someone else an owner first.")
    return member


@router.patch("/members/{member_id}")
async def update_member(member_id: uuid.UUID, body: RoleUpdate, ctx: AdminCtx) -> MemberOut:
    member = await _editable_member(ctx, member_id)
    if body.role == "owner" and ctx.role != Role.OWNER:
        raise ForbiddenError("Only an owner can make someone an owner.")
    ctx.audit("member.role_changed", "member", member, email=member.user.email, before=member.role, after=body.role)
    member.role = body.role
    await ctx.session.commit()
    return MemberOut.model_validate(member)


@router.delete("/members/{member_id}")
async def remove_member(member_id: uuid.UUID, ctx: AdminCtx) -> Message:
    member = await _editable_member(ctx, member_id)
    ctx.audit("member.removed", "member", member, email=member.user.email)
    await ctx.session.delete(member)
    await ctx.session.commit()
    return Message(message="Member removed.")


@router.get("/invitations")
async def list_invitations(ctx: AdminCtx) -> list[InvitationOut]:
    rows = await ctx.session.scalars(
        ctx.repo.select(Invitation, Invitation.accepted_at.is_(None), Invitation.expires_at > func.now()).order_by(
            Invitation.created_at.desc()
        )
    )
    return [InvitationOut.model_validate(row) for row in rows]


@router.post("/invitations", status_code=201)
async def invite(body: InvitationIn, ctx: AdminCtx) -> InvitationCreated:
    email = body.email.lower()
    if await ctx.session.scalar(
        ctx.repo.select(Membership).join(User, User.id == Membership.user_id).where(User.email == email)
    ):
        raise ConflictError(f"{email} is already a member.")
    token = secrets.token_urlsafe(32)
    invitation = Invitation(
        organization_id=ctx.org_id,
        email=email,
        role=body.role,
        token_hash=hash_token(token),
        invited_by_id=ctx.user_id,
        expires_at=datetime.now(UTC) + timedelta(days=7),
    )
    ctx.session.add(invitation)
    await ctx.session.flush()
    ctx.audit("member.invited", "invitation", invitation, email=email, role=body.role)
    await ctx.session.commit()
    return InvitationCreated(
        **InvitationOut.model_validate(invitation).model_dump(),
        accept_url=f"{get_settings().public_url}/invite/{token}",
    )


@router.delete("/invitations/{invitation_id}")
async def revoke_invitation(invitation_id: uuid.UUID, ctx: AdminCtx) -> Message:
    invitation = await ctx.repo.get(Invitation, invitation_id)
    ctx.audit("member.invitation_revoked", "invitation", invitation, email=invitation.email)
    await ctx.session.delete(invitation)
    await ctx.session.commit()
    return Message(message="Invitation revoked.")


@router.get("/audit-events")
async def audit_events(ctx: AdminCtx, paging: Paging, action: str | None = None) -> Page[AuditEventOut]:
    statement = ctx.repo.select(AuditEvent).order_by(AuditEvent.created_at.desc())
    if action:
        statement = statement.where(AuditEvent.action.startswith(action, autoescape=True))
    rows, total = await ctx.repo.page(statement, paging.limit, paging.offset)
    return Page(
        items=[AuditEventOut.model_validate(r) for r in rows], total=total, limit=paging.limit, offset=paging.offset
    )
