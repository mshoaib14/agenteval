"""Loads two runs, compares them and stores the result."""

import uuid

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.exceptions import ConflictError, InvalidInputError
from app.evaluation.regression import (
    CaseOutcome,
    RegressionThresholds,
    RunFacts,
    compare_runs,
    metric_means,
)
from app.models import (
    BaselineComparison,
    EvaluationResult,
    EvaluationRun,
    Project,
    RegressionFinding,
    SnapshotCase,
)
from app.models.enums import RunStatus


async def load_facts(session: AsyncSession, run: EvaluationRun) -> RunFacts:
    rows = await session.execute(
        select(EvaluationResult, SnapshotCase.payload["name"].astext, SnapshotCase.payload["input"].astext)
        .join(SnapshotCase, SnapshotCase.id == EvaluationResult.snapshot_case_id)
        .where(EvaluationResult.run_id == run.id)
        .options(selectinload(EvaluationResult.metrics))
        .order_by(EvaluationResult.position)
    )
    cases = {
        result.case_key: CaseOutcome(
            result_id=result.id,
            case_key=result.case_key,
            name=(name or text)[:200],
            status=result.status,
            score=result.score,
            latency_ms=result.latency_ms,
            metrics={m.metric_key: (m.score, m.passed, m.method) for m in result.metrics},
        )
        for result, name, text in rows.all()
    }
    return RunFacts(
        score=run.score,
        pass_rate=run.pass_rate,
        cost_usd=run.cost_usd,
        latency_avg_ms=run.latency_avg_ms,
        latency_p95_ms=run.latency_p95_ms,
        metric_means=metric_means(cases),
        cases=cases,
    )


async def create_comparison(
    session: AsyncSession, baseline: EvaluationRun, candidate: EvaluationRun
) -> BaselineComparison:
    """Compare and persist. Comparing the same pair again replaces the stored result."""
    if baseline.id == candidate.id:
        raise InvalidInputError("Choose two different runs.")
    if baseline.project_id != candidate.project_id:
        raise InvalidInputError("Both runs must belong to the same project.")
    if baseline.kind != candidate.kind:
        raise InvalidInputError("A security scan can only be compared with another security scan.")
    for run in (baseline, candidate):
        if run.status != RunStatus.COMPLETED:
            raise ConflictError(f'"{run.name}" has not completed, so it cannot be compared.')
    project = await session.get_one(Project, candidate.project_id)
    thresholds = RegressionThresholds.model_validate(project.regression_thresholds)
    report = compare_runs(await load_facts(session, baseline), await load_facts(session, candidate), thresholds)
    await session.execute(
        delete(BaselineComparison).where(
            BaselineComparison.baseline_run_id == baseline.id, BaselineComparison.candidate_run_id == candidate.id
        )
    )
    comparison = BaselineComparison(
        id=uuid.uuid4(),
        organization_id=candidate.organization_id,
        project_id=project.id,
        baseline_run_id=baseline.id,
        candidate_run_id=candidate.id,
        decision=report.decision,
        explanation=report.explanation,
        summary=report.summary,
        thresholds=thresholds.model_dump(),
        is_demo=candidate.is_demo,
    )
    comparison.findings = [
        RegressionFinding(
            organization_id=candidate.organization_id,
            position=position,
            type=finding.type,
            level=finding.level,
            metric_key=finding.metric_key,
            case_key=finding.case.case_key if finding.case else None,
            case_name=finding.case.name if finding.case else None,
            baseline_value=finding.baseline_value,
            candidate_value=finding.candidate_value,
            message=finding.message,
            baseline_result_id=finding.baseline_case.result_id if finding.baseline_case else None,
            candidate_result_id=finding.case.result_id if finding.case else None,
        )
        for position, finding in enumerate(report.findings)
    ]
    session.add(comparison)
    await session.flush()
    return comparison


async def compare_with_project_baseline(session: AsyncSession, run: EvaluationRun) -> BaselineComparison | None:
    project = await session.get_one(Project, run.project_id)
    if project.baseline_run_id is None or project.baseline_run_id == run.id:
        return None
    baseline = await session.get(EvaluationRun, project.baseline_run_id)
    if baseline is None or baseline.status != RunStatus.COMPLETED or baseline.kind != run.kind:
        return None
    return await create_comparison(session, baseline, run)
