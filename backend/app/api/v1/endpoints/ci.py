"""Small, stable surface for pipelines. See docs/github-actions.md."""

import uuid
from datetime import UTC, datetime, timedelta
from typing import Annotated, Any

from fastapi import APIRouter, Header
from pydantic import Field

from app.api.deps import EvaluateCtx, ReadCtx
from app.api.v1.endpoints.runs import start_run
from app.core.config import get_settings
from app.core.exceptions import InvalidInputError
from app.models import BackgroundJob, BaselineComparison, EvaluationProfile, EvaluationRun
from app.models.enums import Decision, RunStatus
from app.schemas.common import Out, Schema
from app.schemas.evaluations import RunCreate, RunSource

router = APIRouter(prefix="/ci", tags=["CI/CD"])


class CiRunIn(Schema):
    # The profile's id or its exact name.
    profile: str = Field(min_length=1, max_length=160)
    model: str | None = Field(default=None, max_length=120)
    project_version_id: uuid.UUID | None = None
    source: RunSource = Field(default_factory=RunSource)


class CiRunOut(Out):
    id: uuid.UUID
    name: str
    status: str
    finished: bool
    # True once the run finished and nothing blocks the release.
    passed: bool | None
    gate_decision: str | None
    regression_decision: str | None
    regression_explanation: str | None
    message: str
    completed_cases: int
    total_cases: int
    passed_cases: int
    failed_cases: int
    error_cases: int
    score: float | None
    pass_rate: float | None
    gates: list[dict[str, Any]]
    url: str


async def _settling(ctx: ReadCtx, run: EvaluationRun) -> bool:
    """A completed run is compared with the project's baseline next. Wait for that verdict, within reason."""
    if run.status != RunStatus.COMPLETED or run.finished_at is None:
        return False
    if datetime.now(UTC) - run.finished_at > timedelta(minutes=2):
        return False
    job = ctx.repo.select(BackgroundJob, BackgroundJob.run_id == run.id, BackgroundJob.status == "running")
    return await ctx.session.scalar(job.limit(1)) is not None


async def _status(ctx: ReadCtx, run: EvaluationRun) -> CiRunOut:
    comparison = await ctx.session.scalar(
        ctx.repo.select(BaselineComparison, BaselineComparison.candidate_run_id == run.id)
        .order_by(BaselineComparison.created_at.desc())
        .limit(1)
    )
    finished = RunStatus(run.status).is_terminal and not await _settling(ctx, run)
    passed: bool | None = None
    if finished and run.status == RunStatus.COMPLETED:
        failed = [gate["label"] for gate in run.gate_results if not gate["passed"] and gate["blocking"]]
        if failed:
            passed, message = False, f"Failed gates: {', '.join(failed)}."
        elif run.gate_results:
            passed, message = True, "All blocking gates passed."
        else:
            # No gates: fall back to the cases themselves rather than passing anything.
            passed = run.failed_cases == 0 and run.error_cases == 0
            message = "All cases passed." if passed else "The profile has no gates and some cases failed."
        if comparison and comparison.decision == Decision.FAILED:
            passed, message = False, f"{'' if passed else message + ' '}Regression against the baseline."
    elif finished:
        passed, message = False, run.error or f"The run was {run.status}."
    else:
        message = f"{run.completed_cases} of {run.total_cases} cases done."
    return CiRunOut(
        id=run.id,
        name=run.name,
        status=run.status,
        finished=finished,
        passed=passed,
        gate_decision=run.gate_decision,
        regression_decision=comparison.decision if comparison else None,
        regression_explanation=comparison.explanation if comparison else None,
        message=message,
        completed_cases=run.completed_cases,
        total_cases=run.total_cases,
        passed_cases=run.passed_cases,
        failed_cases=run.failed_cases,
        error_cases=run.error_cases,
        score=run.score,
        pass_rate=run.pass_rate,
        gates=run.gate_results,
        url=f"{get_settings().public_url}/evaluations/{run.id}",
    )


@router.post("/evaluations", status_code=202, summary="Start an evaluation from a pipeline")
async def start(
    body: CiRunIn, ctx: EvaluateCtx, idempotency_key: Annotated[str | None, Header(max_length=120)] = None
) -> CiRunOut:
    try:
        condition = EvaluationProfile.id == uuid.UUID(body.profile)
    except ValueError:
        condition = EvaluationProfile.name == body.profile
    profile = await ctx.session.scalar(ctx.repo.select(EvaluationProfile, condition))
    if profile is None:
        raise InvalidInputError(f'No evaluation profile matches "{body.profile}".', code="profile_not_found")
    request = RunCreate(
        profile_id=profile.id, model=body.model, project_version_id=body.project_version_id, source=body.source
    )
    return await _status(ctx, await start_run(ctx, request, "ci", idempotency_key))


@router.get("/evaluations/{run_id}", summary="Status and verdict. Poll until finished is true")
async def status(run_id: uuid.UUID, ctx: ReadCtx) -> CiRunOut:
    return await _status(ctx, await ctx.repo.get(EvaluationRun, run_id, label="Run"))
