import uuid

from fastapi import APIRouter
from sqlalchemy import select

from app.api.deps import Context, EvaluateCtx, Paging, ReadCtx, WriteCtx
from app.core.exceptions import ConflictError, InvalidInputError
from app.evaluation.datasets import snapshot_dataset
from app.evaluation.regression import RegressionThresholds, RunFacts, compare_runs
from app.models import (
    Dataset,
    DatasetVersion,
    EvaluationProfile,
    EvaluationRun,
    Experiment,
    ExperimentVariant,
    Project,
)
from app.models.enums import RunStatus
from app.schemas.common import Message, Page
from app.schemas.comparisons import ExperimentListItem, ExperimentOut, VariantOut
from app.schemas.evaluations import RunCreate
from app.schemas.workspace import ExperimentIn
from app.services import run_queries
from app.services.comparisons import load_facts
from app.services.queue import enqueue_run
from app.services.runs import RunService

router = APIRouter(prefix="/experiments", tags=["Experiments"])


def _status(runs: list[EvaluationRun]) -> str:
    if all(RunStatus(run.status).is_terminal for run in runs):
        return "completed" if all(run.status == RunStatus.COMPLETED for run in runs) else "incomplete"
    return "running"


def _list_item(experiment: Experiment, runs: dict[uuid.UUID, EvaluationRun]) -> ExperimentListItem:
    ordered = [runs[variant.run_id] for variant in experiment.variants]
    status = _status(ordered)
    scored = [
        (run.score, variant.label) for variant, run in zip(experiment.variants, ordered, strict=True)
        if run.score is not None
    ]  # fmt: skip
    return ExperimentListItem(
        id=experiment.id,
        name=experiment.name,
        hypothesis=experiment.hypothesis,
        project_id=experiment.project_id,
        is_demo=experiment.is_demo,
        created_at=experiment.created_at,
        status=status,
        variant_labels=[variant.label for variant in experiment.variants],
        # Highest observed score only. Whether the difference is real is shown on the detail page.
        best_label=max(scored)[1] if status == "completed" and scored else None,
    )


async def _runs(ctx: Context, experiments: list[Experiment]) -> dict[uuid.UUID, EvaluationRun]:
    ids = [variant.run_id for experiment in experiments for variant in experiment.variants]
    rows = await ctx.session.scalars(select(EvaluationRun).where(EvaluationRun.id.in_(ids)))
    return {run.id: run for run in rows}


@router.get("")
async def list_experiments(
    ctx: ReadCtx, paging: Paging, project_id: uuid.UUID | None = None
) -> Page[ExperimentListItem]:
    statement = ctx.repo.select(Experiment).order_by(Experiment.created_at.desc())
    if project_id:
        statement = statement.where(Experiment.project_id == project_id)
    rows, total = await ctx.repo.page(statement, paging.limit, paging.offset)
    runs = await _runs(ctx, rows)
    return Page(items=[_list_item(r, runs) for r in rows], total=total, limit=paging.limit, offset=paging.offset)


@router.post("", status_code=201, summary="Run several configurations against one dataset snapshot")
async def create_experiment(body: ExperimentIn, ctx: EvaluateCtx) -> ExperimentOut:
    base = await ctx.repo.get(EvaluationProfile, body.profile_id, label="Profile")
    dataset = await ctx.repo.get(Dataset, base.dataset_id)
    snapshot = await snapshot_dataset(ctx.session, dataset)
    experiment = Experiment(
        organization_id=ctx.org_id,
        name=body.name,
        hypothesis=body.hypothesis,
        project_id=base.project_id,
        dataset_version_id=snapshot.id,
    )
    service, runs = RunService(ctx.session, ctx.organization), []
    for position, variant in enumerate(body.variants):
        profile = base
        if variant.profile_id and variant.profile_id != base.id:
            profile = await ctx.repo.get(EvaluationProfile, variant.profile_id, label="Profile")
            if profile.project_id != base.project_id or profile.dataset_id != base.dataset_id:
                raise InvalidInputError("Every variant's profile must use the same project and dataset.")
        run = await service.from_profile(
            profile,
            RunCreate(
                profile_id=profile.id,
                name=f"{body.name}: {variant.label}"[:200],
                project_version_id=variant.project_version_id,
                provider_config_id=variant.provider_config_id,
                model=variant.model,
            ),
            trigger="experiment",
            user_id=ctx.user_id,
            snapshot=snapshot,
        )
        runs.append(run)
        experiment.variants.append(
            ExperimentVariant(organization_id=ctx.org_id, position=position, label=variant.label, run_id=run.id)
        )
    ctx.session.add(experiment)
    await ctx.session.flush()
    ctx.audit("experiment.created", "experiment", experiment, variants=len(runs))
    await ctx.session.commit()
    for run in runs:
        await enqueue_run(ctx.session, run)
    return await get_experiment(experiment.id, ctx)


@router.get("/{experiment_id}")
async def get_experiment(experiment_id: uuid.UUID, ctx: ReadCtx) -> ExperimentOut:
    experiment = await ctx.repo.get(Experiment, experiment_id)
    runs = await _runs(ctx, [experiment])
    project = await ctx.session.get_one(Project, experiment.project_id)
    version = await ctx.session.get_one(DatasetVersion, experiment.dataset_version_id)
    ordered = [runs[variant.run_id] for variant in experiment.variants]
    summaries = await run_queries.summaries(ctx.session, ordered)
    limits = RegressionThresholds.model_validate(project.regression_thresholds)

    control: RunFacts | None = None
    if ordered[0].status == RunStatus.COMPLETED:
        control = await load_facts(ctx.session, ordered[0])
    variants = []
    for variant, run, summary in zip(experiment.variants, ordered, summaries, strict=True):
        versus = None
        if control and variant.position > 0 and run.status == RunStatus.COMPLETED:
            report = compare_runs(control, await load_facts(ctx.session, run), limits)
            versus = {"decision": report.decision, "explanation": report.explanation, **report.summary}
        variants.append(
            VariantOut(
                id=variant.id,
                position=variant.position,
                label=variant.label,
                run=summary,
                metrics=run.summary.get("metrics", []),
                versus_control=versus,
            )
        )
    return ExperimentOut(
        **_list_item(experiment, runs).model_dump(),
        dataset_name=version.dataset_name,
        dataset_version_number=version.number,
        case_count=version.case_count,
        variants=variants,
    )


@router.delete("/{experiment_id}")
async def delete_experiment(experiment_id: uuid.UUID, ctx: WriteCtx) -> Message:
    experiment = await ctx.repo.get(Experiment, experiment_id)
    if _status(list((await _runs(ctx, [experiment])).values())) == "running":
        raise ConflictError("Cancel the experiment's runs before deleting it.")
    ctx.audit("experiment.deleted", "experiment", experiment)
    await ctx.session.delete(experiment)
    await ctx.session.commit()
    return Message(message="Experiment deleted. Its runs are kept.")
