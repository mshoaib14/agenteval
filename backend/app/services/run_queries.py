"""Read models for runs and results, shared by the UI, CI and export endpoints."""

import uuid
from collections.abc import Sequence

from sqlalchemy import func, literal, select
from sqlalchemy.dialects.postgresql import aggregate_order_by
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import DatasetVersion, EvaluationResult, EvaluationRun
from app.schemas.evaluations import RunDetail, RunSummary

MAX_STRIP = 600


async def strips(session: AsyncSession, runs: Sequence[EvaluationRun]) -> dict[uuid.UUID, str]:
    """One status character per case, in case order. Runs above MAX_STRIP cases are left out."""
    ids = [run.id for run in runs if 0 < run.total_cases <= MAX_STRIP]
    if not ids:
        return {}
    rows = await session.execute(
        select(
            EvaluationResult.run_id,
            func.string_agg(
                func.concat(EvaluationResult.position, ":", func.left(EvaluationResult.status, 1)),
                aggregate_order_by(literal(","), EvaluationResult.position),
            ),
        )
        .where(EvaluationResult.run_id.in_(ids))
        .group_by(EvaluationResult.run_id)
    )
    totals = {run.id: run.total_cases for run in runs}
    result = {run_id: "." * totals[run_id] for run_id in ids}
    for run_id, packed in rows.all():
        cells = ["."] * totals[run_id]
        for item in packed.split(","):
            position, _, status = item.partition(":")
            cells[int(position) - 1] = status
        result[run_id] = "".join(cells)
    return result


async def summaries(session: AsyncSession, runs: Sequence[EvaluationRun]) -> list[RunSummary]:
    packed = await strips(session, runs)
    items = [RunSummary.model_validate(run) for run in runs]
    for item in items:
        item.strip = packed.get(item.id, "")
    return items


async def detail(session: AsyncSession, run: EvaluationRun) -> RunDetail:
    version = await session.get_one(DatasetVersion, run.dataset_version_id)
    data = RunSummary.model_validate(run).model_dump()
    data["strip"] = (await strips(session, [run])).get(run.id, "")
    return RunDetail(
        **data,
        dataset_version_id=run.dataset_version_id,
        dataset_name=version.dataset_name,
        dataset_version_number=version.number,
        project_version_id=run.project_version_id,
        config=run.config,
        source=run.source,
        summary=run.summary,
        gate_results=run.gate_results,
        judge_input_tokens=run.judge_input_tokens,
        judge_output_tokens=run.judge_output_tokens,
        cancel_requested=run.cancel_requested,
        error=run.error,
        trace_id=run.trace_id,
    )
