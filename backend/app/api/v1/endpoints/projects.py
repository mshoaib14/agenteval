import uuid
from typing import Annotated

from fastapi import APIRouter, Query
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError

from app.api.deps import AdminCtx, Paging, ReadCtx, WriteCtx
from app.core.exceptions import ConflictError, InvalidInputError
from app.models import Dataset, EvaluationRun, Project, ProjectEnvironment, ProjectVersion, ProviderConfig
from app.models.enums import EnvironmentName, RunStatus
from app.schemas.common import Environment, Message, Page
from app.schemas.workspace import (
    BaselineUpdate,
    EnvironmentIn,
    ProjectIn,
    ProjectListItem,
    ProjectOut,
    ProjectTypeName,
    ProjectUpdate,
    VersionIn,
    VersionOut,
)
from app.utils.outbound import check_url

router = APIRouter(prefix="/projects", tags=["Projects"])


@router.get("")
async def list_projects(
    ctx: ReadCtx,
    paging: Paging,
    search: Annotated[str | None, Query(max_length=120)] = None,
    type: ProjectTypeName | None = None,
) -> Page[ProjectListItem]:
    statement = ctx.repo.select(Project).order_by(Project.updated_at.desc())
    if search:
        statement = statement.where(
            or_(
                Project.name.icontains(search, autoescape=True),
                Project.description.icontains(search, autoescape=True),
                Project.tags.contains([search]),
            )
        )
    if type:
        statement = statement.where(Project.type == type)
    rows, total = await ctx.repo.page(statement, paging.limit, paging.offset)
    ids = [row.id for row in rows]
    runs = {
        project_id: (count, last)
        for project_id, count, last in (
            await ctx.session.execute(
                select(EvaluationRun.project_id, func.count(), func.max(EvaluationRun.created_at))
                .where(EvaluationRun.project_id.in_(ids))
                .group_by(EvaluationRun.project_id)
            )
        ).all()
    }
    datasets = {
        project_id: count
        for project_id, count in (
            await ctx.session.execute(
                select(Dataset.project_id, func.count()).where(Dataset.project_id.in_(ids)).group_by(Dataset.project_id)
            )
        ).all()
    }
    latest = {
        run.project_id: run
        for run in await ctx.session.scalars(
            select(EvaluationRun)
            .where(EvaluationRun.project_id.in_(ids), EvaluationRun.status == RunStatus.COMPLETED)
            .distinct(EvaluationRun.project_id)
            .order_by(EvaluationRun.project_id, EvaluationRun.created_at.desc())
        )
    }
    items = []
    for row in rows:
        item = ProjectListItem.model_validate(row)
        item.run_count, item.last_run_at = runs.get(row.id, (0, None))
        item.dataset_count = datasets.get(row.id, 0)
        if run := latest.get(row.id):
            item.last_score, item.last_pass_rate = run.score, run.pass_rate
        items.append(item)
    return Page(items=items, total=total, limit=paging.limit, offset=paging.offset)


@router.post("", status_code=201)
async def create_project(body: ProjectIn, ctx: WriteCtx) -> ProjectOut:
    project = Project(organization_id=ctx.org_id, **body.model_dump(), regression_thresholds={})
    project.environments = [ProjectEnvironment(organization_id=ctx.org_id, name=name) for name in EnvironmentName]
    ctx.session.add(project)
    try:
        await ctx.session.flush()
    except IntegrityError as exc:
        raise ConflictError(f'A project named "{body.name}" already exists.') from exc
    ctx.audit("project.created", "project", project)
    await ctx.session.commit()
    return ProjectOut.model_validate(project)


@router.get("/{project_id}")
async def get_project(project_id: uuid.UUID, ctx: ReadCtx) -> ProjectOut:
    return ProjectOut.model_validate(await ctx.repo.get(Project, project_id))


@router.patch("/{project_id}")
async def update_project(project_id: uuid.UUID, body: ProjectUpdate, ctx: WriteCtx) -> ProjectOut:
    project = await ctx.repo.get(Project, project_id)
    changes = body.model_dump(exclude_unset=True, exclude_none=True)
    for name, value in changes.items():
        setattr(project, name, value)
    try:
        await ctx.session.flush()
    except IntegrityError as exc:
        raise ConflictError(f'A project named "{body.name}" already exists.') from exc
    ctx.audit("project.updated", "project", project, fields=sorted(changes))
    await ctx.session.commit()
    await ctx.session.refresh(project)
    return ProjectOut.model_validate(project)


@router.delete("/{project_id}", summary="Delete a project with its versions, profiles and runs")
async def delete_project(project_id: uuid.UUID, ctx: WriteCtx) -> Message:
    project = await ctx.repo.get(Project, project_id)
    ctx.audit("project.deleted", "project", project)
    await ctx.session.delete(project)
    await ctx.session.commit()
    return Message(message="Project deleted.")


@router.put("/{project_id}/environments/{name}")
async def update_environment(
    project_id: uuid.UUID, name: Environment, body: EnvironmentIn, ctx: AdminCtx
) -> ProjectOut:
    # Admins only: the provider's stored credential is sent to this endpoint.
    if body.name != name:
        raise InvalidInputError("The environment name in the body must match the URL.")
    project = await ctx.repo.get(Project, project_id)
    await ctx.repo.check(ProviderConfig, body.provider_config_id, label="Provider")
    if body.endpoint_url:
        check_url(body.endpoint_url)
    environment = next(item for item in project.environments if item.name == name)
    environment.endpoint_url = body.endpoint_url
    environment.provider_config_id = body.provider_config_id
    environment.model = body.model
    ctx.audit("project.environment_updated", "project", project, environment=name)
    await ctx.session.commit()
    return ProjectOut.model_validate(project)


@router.put("/{project_id}/baseline", summary="Choose the run that new runs are compared with")
async def set_baseline(project_id: uuid.UUID, body: BaselineUpdate, ctx: WriteCtx) -> ProjectOut:
    project = await ctx.repo.get(Project, project_id)
    if body.run_id:
        run = await ctx.repo.get(EvaluationRun, body.run_id, label="Run")
        if run.project_id != project.id or run.status != RunStatus.COMPLETED:
            raise InvalidInputError("The baseline must be a completed run of this project.")
    project.baseline_run_id = body.run_id
    ctx.audit("project.baseline_changed", "project", project, run_id=str(body.run_id) if body.run_id else None)
    await ctx.session.commit()
    await ctx.session.refresh(project)
    return ProjectOut.model_validate(project)


@router.get("/{project_id}/versions")
async def list_versions(project_id: uuid.UUID, ctx: ReadCtx) -> list[VersionOut]:
    await ctx.repo.get(Project, project_id)
    rows = await ctx.session.scalars(
        ctx.repo.select(ProjectVersion, ProjectVersion.project_id == project_id).order_by(
            ProjectVersion.created_at.desc()
        )
    )
    return [VersionOut.model_validate(row) for row in rows]


@router.post("/{project_id}/versions", status_code=201, summary="Versions are immutable; create a new one to change it")
async def create_version(project_id: uuid.UUID, body: VersionIn, ctx: WriteCtx) -> VersionOut:
    project = await ctx.repo.get(Project, project_id)
    version = ProjectVersion(
        organization_id=ctx.org_id,
        project_id=project.id,
        label=body.label,
        notes=body.notes,
        config=body.config.model_dump(mode="json"),
    )
    ctx.session.add(version)
    try:
        await ctx.session.flush()
    except IntegrityError as exc:
        raise ConflictError(f'This project already has a version "{body.label}".') from exc
    ctx.audit("project.version_created", "project_version", version, project=project.name)
    await ctx.session.commit()
    return VersionOut.model_validate(version)


@router.delete("/{project_id}/versions/{version_id}")
async def delete_version(project_id: uuid.UUID, version_id: uuid.UUID, ctx: WriteCtx) -> Message:
    version = await ctx.repo.get(ProjectVersion, version_id, label="Version")
    if version.project_id != project_id:
        raise InvalidInputError("That version belongs to another project.")
    ctx.audit("project.version_deleted", "project_version", version)
    await ctx.session.delete(version)
    await ctx.session.commit()
    return Message(message="Version deleted. Past runs keep their own copy of its configuration.")
