import uuid
from datetime import UTC, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Header, Query
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.api.deps import Context, EvaluateCtx, Paging, ReadCtx, WriteCtx
from app.core.exceptions import ConflictError, NotFoundError
from app.db.session import session_factory
from app.models import DatasetVersion, EvaluationProfile, EvaluationResult, EvaluationRun, MetricResult, SnapshotCase
from app.models.enums import RunStatus
from app.schemas.common import Message, Page
from app.schemas.evaluations import (
    MetricResultOut,
    ResultDetail,
    ResultRow,
    ResultStatusFilter,
    RunCreate,
    RunDetail,
    RunSummary,
)
from app.services import reports, run_queries
from app.services.queue import enqueue_run
from app.services.runs import RunService

router = APIRouter(prefix="/runs", tags=["Evaluation runs"])
IdempotencyKey = Annotated[
    str | None, Header(max_length=120, description="Repeating a request with the same key returns the first run.")
]


async def start_run(ctx: Context, body: RunCreate, trigger: str, idempotency_key: str | None) -> EvaluationRun:
    if idempotency_key:
        existing = await ctx.session.scalar(
            ctx.repo.select(EvaluationRun, EvaluationRun.idempotency_key == idempotency_key)
        )
        if existing:
            return existing
    profile = await ctx.repo.get(EvaluationProfile, body.profile_id, label="Profile")
    run = await RunService(ctx.session, ctx.organization).from_profile(
        profile, body, trigger=trigger, user_id=ctx.user_id, idempotency_key=idempotency_key
    )
    ctx.audit("run.started", "run", run, trigger=trigger)
    await ctx.session.commit()
    await enqueue_run(ctx.session, run)
    return run


@router.get("")
async def list_runs(
    ctx: ReadCtx,
    paging: Paging,
    project_id: uuid.UUID | None = None,
    profile_id: uuid.UUID | None = None,
    status: Literal["queued", "running", "completed", "failed", "cancelled"] | None = None,
    kind: Literal["quality", "security"] | None = None,
    environment: Literal["development", "staging", "production"] | None = None,
    model: Annotated[str | None, Query(max_length=120)] = None,
    search: Annotated[str | None, Query(max_length=200)] = None,
) -> Page[RunSummary]:
    statement = ctx.repo.select(EvaluationRun).order_by(EvaluationRun.created_at.desc())
    for column, value in (
        (EvaluationRun.project_id, project_id),
        (EvaluationRun.profile_id, profile_id),
        (EvaluationRun.status, status),
        (EvaluationRun.kind, kind),
        (EvaluationRun.environment, environment),
        (EvaluationRun.model, model),
    ):
        if value is not None:
            statement = statement.where(column == value)
    if search:
        statement = statement.where(EvaluationRun.name.icontains(search, autoescape=True))
    rows, total = await ctx.repo.page(statement, paging.limit, paging.offset)
    items = await run_queries.summaries(ctx.session, rows)
    return Page(items=items, total=total, limit=paging.limit, offset=paging.offset)


@router.post("", status_code=202, summary="Start an evaluation. Poll the returned run for progress")
async def create_run(body: RunCreate, ctx: EvaluateCtx, idempotency_key: IdempotencyKey = None) -> RunDetail:
    run = await start_run(ctx, body, "api" if ctx.api_key else "manual", idempotency_key)
    return await run_queries.detail(ctx.session, run)


@router.get("/{run_id}")
async def get_run(run_id: uuid.UUID, ctx: ReadCtx) -> RunDetail:
    return await run_queries.detail(ctx.session, await ctx.repo.get(EvaluationRun, run_id, label="Run"))


@router.post("/{run_id}/cancel", summary="Stop a run. Finished cases are kept")
async def cancel_run(run_id: uuid.UUID, ctx: EvaluateCtx) -> RunDetail:
    run = await ctx.repo.get(EvaluationRun, run_id, label="Run")
    # Lock, so a worker cannot claim the run between the check and the update.
    await ctx.session.refresh(run, with_for_update=True)
    if RunStatus(run.status).is_terminal:
        raise ConflictError(f"This run already {run.status}.")
    run.cancel_requested = True
    if run.status == RunStatus.QUEUED:
        run.status, run.finished_at = RunStatus.CANCELLED, datetime.now(UTC)
    ctx.audit("run.cancelled", "run", run)
    await ctx.session.commit()
    return await run_queries.detail(ctx.session, run)


@router.delete("/{run_id}")
async def delete_run(run_id: uuid.UUID, ctx: WriteCtx) -> Message:
    run = await ctx.repo.get(EvaluationRun, run_id, label="Run")
    if not RunStatus(run.status).is_terminal:
        raise ConflictError("Cancel the run before deleting it.")
    ctx.audit("run.deleted", "run", run)
    await ctx.session.delete(run)
    await ctx.session.commit()
    return Message(message="Run deleted.")


@router.get("/{run_id}/results")
async def list_results(
    run_id: uuid.UUID,
    ctx: ReadCtx,
    paging: Paging,
    status: ResultStatusFilter = None,
    failure_category: Annotated[str | None, Query(max_length=40)] = None,
    failed_metric: Annotated[str | None, Query(max_length=80)] = None,
    search: Annotated[str | None, Query(max_length=200)] = None,
) -> Page[ResultRow]:
    await ctx.repo.get(EvaluationRun, run_id, label="Run")
    statement = (
        ctx.repo.select(EvaluationResult, EvaluationResult.run_id == run_id)
        .join(SnapshotCase, SnapshotCase.id == EvaluationResult.snapshot_case_id)
        .options(selectinload(EvaluationResult.snapshot_case))
        .order_by(EvaluationResult.position)
    )
    if status:
        statement = statement.where(EvaluationResult.status == status)
    if failure_category:
        statement = statement.where(EvaluationResult.failure_category == failure_category)
    if failed_metric:
        statement = statement.where(
            EvaluationResult.metrics.any((MetricResult.metric_key == failed_metric) & MetricResult.passed.is_(False))
        )
    if search:
        statement = statement.where(
            SnapshotCase.payload["input"].astext.icontains(search, autoescape=True)
            | SnapshotCase.payload["name"].astext.icontains(search, autoescape=True)
            | EvaluationResult.output.icontains(search, autoescape=True)
        )
    rows, total = await ctx.repo.page(statement, paging.limit, paging.offset)
    return Page(items=[_row(row) for row in rows], total=total, limit=paging.limit, offset=paging.offset)


def _row(result: EvaluationResult) -> ResultRow:
    payload = result.snapshot_case.payload
    return ResultRow(
        id=result.id,
        position=result.position,
        case_key=result.case_key,
        case_name=payload.get("name") or "",
        input=payload["input"][:1000],
        status=result.status,
        score=result.score,
        output=(result.output or "")[:1000] or None,
        latency_ms=result.latency_ms,
        input_tokens=result.input_tokens,
        output_tokens=result.output_tokens,
        cost_usd=result.cost_usd,
        retries=result.retries,
        error_type=result.error_type,
        failure_category=result.failure_category,
    )


@router.get("/{run_id}/results/{result_id}", summary="One case with its output, trace and scores")
async def get_result(run_id: uuid.UUID, result_id: uuid.UUID, ctx: ReadCtx) -> ResultDetail:
    result = await ctx.repo.get(
        EvaluationResult,
        result_id,
        selectinload(EvaluationResult.metrics),
        selectinload(EvaluationResult.snapshot_case),
        label="Result",
    )
    if result.run_id != run_id:
        raise NotFoundError("Result not found.")
    siblings = select(EvaluationResult.id).where(EvaluationResult.run_id == run_id)
    previous_id = await ctx.session.scalar(
        siblings.where(EvaluationResult.position < result.position).order_by(EvaluationResult.position.desc()).limit(1)
    )
    next_id = await ctx.session.scalar(
        siblings.where(EvaluationResult.position > result.position).order_by(EvaluationResult.position).limit(1)
    )
    row = _row(result).model_dump()
    row |= {"input": result.snapshot_case.payload["input"], "output": result.output}
    return ResultDetail(
        **row,
        run_id=run_id,
        case=result.snapshot_case.payload,
        retrieved_context=result.retrieved_context,
        tool_calls=result.tool_calls,
        trace=result.trace,
        error_message=result.error_message,
        metrics=[MetricResultOut.model_validate(metric) for metric in result.metrics],
        previous_id=previous_id,
        next_id=next_id,
    )


@router.get("/{run_id}/export", summary="Full report as JSON, CSV or JUnit XML", response_class=StreamingResponse)
async def export_run(
    run_id: uuid.UUID, ctx: ReadCtx, format: Literal["json", "csv", "junit"] = "json"
) -> StreamingResponse:
    run = await ctx.repo.get(EvaluationRun, run_id, label="Run")
    if not RunStatus(run.status).is_terminal:
        raise ConflictError("The run is still in progress. Export it when it finishes.")
    render, media, extension = {
        "json": (reports.json_report, "application/json", "json"),
        "csv": (reports.csv_report, "text/csv", "csv"),
        "junit": (reports.junit_report, "application/xml", "xml"),
    }[format]
    return StreamingResponse(
        render(session_factory(), run),
        media_type=media,
        headers={"Content-Disposition": f'attachment; filename="agenteval-run-{run.id.hex[:8]}.{extension}"'},
    )


@router.get("/{run_id}/dataset", summary="The snapshot this run used")
async def get_run_dataset(run_id: uuid.UUID, ctx: ReadCtx) -> dict[str, object]:
    run = await ctx.repo.get(EvaluationRun, run_id, label="Run")
    version = await ctx.repo.get(DatasetVersion, run.dataset_version_id)
    return {
        "id": version.id,
        "dataset_id": version.dataset_id,
        "name": version.dataset_name,
        "number": version.number,
        "case_count": version.case_count,
        "content_hash": version.content_hash,
    }
