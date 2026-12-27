import uuid
from typing import Annotated, Literal

from fastapi import APIRouter, Query
from sqlalchemy import func, select
from sqlalchemy.orm import joinedload, selectinload

from app.api.deps import Context, EvaluateCtx, Paging, ReadCtx
from app.core.exceptions import InvalidInputError
from app.models import (
    BaselineComparison,
    EvaluationResult,
    EvaluationRun,
    Project,
    RegressionFinding,
    SnapshotCase,
)
from app.schemas.common import Page
from app.schemas.comparisons import (
    ComparisonIn,
    ComparisonListItem,
    ComparisonOut,
    RegressionFindingOut,
    SideBySideCell,
    SideBySideRow,
)
from app.services import run_queries
from app.services.comparisons import create_comparison

router = APIRouter(prefix="/comparisons", tags=["Comparisons and regressions"])


async def _items(ctx: Context, rows: list[BaselineComparison]) -> list[ComparisonListItem]:
    runs = {
        item.id: item
        for item in await run_queries.summaries(
            ctx.session, list({r.id: r for c in rows for r in (c.baseline_run, c.candidate_run)}.values())
        )
    }
    names = {
        project_id: name
        for project_id, name in (
            await ctx.session.execute(
                select(Project.id, Project.name).where(Project.id.in_({row.project_id for row in rows}))
            )
        ).all()
    }
    counts = {
        comparison_id: count
        for comparison_id, count in (
            await ctx.session.execute(
                select(RegressionFinding.comparison_id, func.count())
                .where(RegressionFinding.comparison_id.in_([row.id for row in rows]))
                .group_by(RegressionFinding.comparison_id)
            )
        ).all()
    }
    return [
        ComparisonListItem(
            id=row.id,
            project_id=row.project_id,
            project_name=names[row.project_id],
            decision=row.decision,
            explanation=row.explanation,
            is_demo=row.is_demo,
            created_at=row.created_at,
            baseline_run=runs[row.baseline_run_id],
            candidate_run=runs[row.candidate_run_id],
            finding_count=counts.get(row.id, 0),
        )
        for row in rows
    ]


@router.get("")
async def list_comparisons(
    ctx: ReadCtx,
    paging: Paging,
    project_id: uuid.UUID | None = None,
    decision: Literal["passed", "warning", "failed"] | None = None,
    candidate_run_id: uuid.UUID | None = None,
) -> Page[ComparisonListItem]:
    statement = (
        ctx.repo.select(BaselineComparison)
        .options(joinedload(BaselineComparison.baseline_run), joinedload(BaselineComparison.candidate_run))
        .order_by(BaselineComparison.created_at.desc())
    )
    if project_id:
        statement = statement.where(BaselineComparison.project_id == project_id)
    if decision:
        statement = statement.where(BaselineComparison.decision == decision)
    if candidate_run_id:
        statement = statement.where(BaselineComparison.candidate_run_id == candidate_run_id)
    rows, total = await ctx.repo.page(statement, paging.limit, paging.offset)
    return Page(items=await _items(ctx, rows), total=total, limit=paging.limit, offset=paging.offset)


@router.post("", status_code=201, summary="Compare a candidate run with a baseline and store the decision")
async def compare(body: ComparisonIn, ctx: EvaluateCtx) -> ComparisonOut:
    baseline = await ctx.repo.get(EvaluationRun, body.baseline_run_id, label="Baseline run")
    candidate = await ctx.repo.get(EvaluationRun, body.candidate_run_id, label="Candidate run")
    comparison = await create_comparison(ctx.session, baseline, candidate)
    ctx.audit("comparison.created", "comparison", comparison, decision=comparison.decision)
    await ctx.session.commit()
    return await get_comparison(comparison.id, ctx)


@router.get("/side-by-side", summary="Outputs of up to six runs, case by case")
async def side_by_side(
    ctx: ReadCtx,
    paging: Paging,
    run_id: Annotated[list[uuid.UUID], Query(min_length=2, max_length=6)],
    changed_only: Annotated[bool, Query(description="Only cases whose status differs between runs")] = False,
) -> Page[SideBySideRow]:
    if len(set(run_id)) != len(run_id):
        raise InvalidInputError("List each run once.")
    for item in run_id:
        await ctx.repo.get(EvaluationRun, item, label="Run")
    keys = (
        select(EvaluationResult.case_key, func.min(EvaluationResult.position).label("position"))
        .where(EvaluationResult.run_id.in_(run_id), EvaluationResult.organization_id == ctx.org_id)
        .group_by(EvaluationResult.case_key)
    )
    if changed_only:
        keys = keys.having(func.count(EvaluationResult.status.distinct()) > 1)
    total = await ctx.session.scalar(select(func.count()).select_from(keys.subquery())) or 0
    page = (
        await ctx.session.execute(
            keys.order_by("position", EvaluationResult.case_key).limit(paging.limit).offset(paging.offset)
        )
    ).all()
    results = (
        await ctx.session.execute(
            select(EvaluationResult, SnapshotCase.payload)
            .join(SnapshotCase, SnapshotCase.id == EvaluationResult.snapshot_case_id)
            .where(EvaluationResult.run_id.in_(run_id), EvaluationResult.case_key.in_([row.case_key for row in page]))
        )
    ).all()
    by_case: dict[str, dict[uuid.UUID, tuple[EvaluationResult, dict[str, object]]]] = {}
    for result, payload in results:
        by_case.setdefault(result.case_key, {})[result.run_id] = (result, payload)
    rows = []
    for key, _ in page:
        found = by_case[key]
        payload = next(iter(found.values()))[1]
        rows.append(
            SideBySideRow(
                case_key=key,
                name=str(payload.get("name") or ""),
                input=str(payload["input"])[:4000],
                expected=(
                    str(value) if (value := payload.get("reference_answer") or payload.get("expected_output")) else None
                ),
                cells=[_cell(found[item][0]) if item in found else _cell(None) for item in run_id],
            )
        )
    return Page(items=rows, total=total, limit=paging.limit, offset=paging.offset)


def _cell(result: EvaluationResult | None) -> SideBySideCell:
    if result is None:
        return SideBySideCell(result_id=None, status=None, score=None, output=None, latency_ms=None)
    return SideBySideCell(
        result_id=result.id,
        status=result.status,
        score=result.score,
        output=result.output or result.error_message,
        latency_ms=result.latency_ms,
    )


@router.get("/{comparison_id}")
async def get_comparison(comparison_id: uuid.UUID, ctx: ReadCtx) -> ComparisonOut:
    row = await ctx.repo.get(
        BaselineComparison,
        comparison_id,
        joinedload(BaselineComparison.baseline_run),
        joinedload(BaselineComparison.candidate_run),
        selectinload(BaselineComparison.findings),
        label="Comparison",
    )
    item = (await _items(ctx, [row]))[0]
    return ComparisonOut(
        **item.model_dump(),
        summary=row.summary,
        thresholds=row.thresholds,
        findings=[RegressionFindingOut.model_validate(finding) for finding in row.findings],
    )
