import uuid

from fastapi import APIRouter
from sqlalchemy.exc import IntegrityError

from app.api.deps import Context, Paging, ReadCtx, WriteCtx
from app.core.exceptions import ConflictError, InvalidInputError
from app.evaluation.registry import all_metrics, package_installed
from app.models import Dataset, EvaluationProfile, Project, ProjectVersion, ProviderConfig
from app.schemas.common import Message, Page
from app.schemas.evaluations import GATE_METRICS, MetricInfo, ProfileIn, ProfileOut
from app.services.runs import RunService

router = APIRouter(tags=["Evaluation profiles"])


@router.get("/metrics", summary="Every metric, with its definition, methods and limitations")
async def list_metrics(ctx: ReadCtx) -> list[MetricInfo]:
    result = []
    for spec in all_metrics().values():
        available = spec.package is None or package_installed(spec.package)
        result.append(
            MetricInfo(
                key=spec.key,
                name=spec.name,
                category=spec.category,
                scope=spec.scope,
                methods=[method.value for method in spec.methods],
                description=spec.description,
                requirements=spec.requirements,
                limitations=spec.limitations,
                score_range=spec.score_range,
                default_threshold=spec.default_threshold,
                version=spec.version,
                available=available,
                unavailable_reason=None if available else f"The {spec.package} package is not installed.",
            )
        )
    return result


@router.get("/gate-metrics", summary="Run-level measurements that gates can use")
async def list_gate_metrics(ctx: ReadCtx) -> dict[str, str]:
    return GATE_METRICS


async def _validate(ctx: Context, body: ProfileIn) -> None:
    await ctx.repo.get(Project, body.project_id)
    await ctx.repo.get(Dataset, body.dataset_id)
    version = await ctx.repo.check(ProjectVersion, body.project_version_id, label="Project version")
    if version and version.project_id != body.project_id:
        raise InvalidInputError("That version belongs to another project.")
    await ctx.repo.check(ProviderConfig, body.provider_config_id, label="Provider")
    await RunService(ctx.session, ctx.organization).validate_settings(body.settings)


async def _flush(ctx: Context, name: str) -> None:
    try:
        await ctx.session.flush()
    except IntegrityError as exc:
        raise ConflictError(f'A profile named "{name}" already exists.') from exc


@router.get("/profiles")
async def list_profiles(ctx: ReadCtx, paging: Paging, project_id: uuid.UUID | None = None) -> Page[ProfileOut]:
    statement = ctx.repo.select(EvaluationProfile).order_by(EvaluationProfile.updated_at.desc())
    if project_id:
        statement = statement.where(EvaluationProfile.project_id == project_id)
    rows, total = await ctx.repo.page(statement, paging.limit, paging.offset)
    return Page(
        items=[ProfileOut.model_validate(r) for r in rows], total=total, limit=paging.limit, offset=paging.offset
    )


@router.post("/profiles", status_code=201)
async def create_profile(body: ProfileIn, ctx: WriteCtx) -> ProfileOut:
    await _validate(ctx, body)
    profile = EvaluationProfile(
        organization_id=ctx.org_id,
        settings=body.settings.model_dump(mode="json"),
        **body.model_dump(exclude={"settings"}),
    )
    ctx.session.add(profile)
    await _flush(ctx, body.name)
    ctx.audit("profile.created", "profile", profile)
    await ctx.session.commit()
    return ProfileOut.model_validate(profile)


@router.get("/profiles/{profile_id}")
async def get_profile(profile_id: uuid.UUID, ctx: ReadCtx) -> ProfileOut:
    return ProfileOut.model_validate(await ctx.repo.get(EvaluationProfile, profile_id, label="Profile"))


@router.put("/profiles/{profile_id}")
async def update_profile(profile_id: uuid.UUID, body: ProfileIn, ctx: WriteCtx) -> ProfileOut:
    profile = await ctx.repo.get(EvaluationProfile, profile_id, label="Profile")
    await _validate(ctx, body)
    for name, value in body.model_dump(exclude={"settings"}).items():
        setattr(profile, name, value)
    profile.settings = body.settings.model_dump(mode="json")
    await _flush(ctx, body.name)
    ctx.audit("profile.updated", "profile", profile)
    await ctx.session.commit()
    await ctx.session.refresh(profile)
    return ProfileOut.model_validate(profile)


@router.delete("/profiles/{profile_id}")
async def delete_profile(profile_id: uuid.UUID, ctx: WriteCtx) -> Message:
    profile = await ctx.repo.get(EvaluationProfile, profile_id, label="Profile")
    ctx.audit("profile.deleted", "profile", profile)
    await ctx.session.delete(profile)
    await ctx.session.commit()
    return Message(message="Profile deleted. Its runs are kept.")
