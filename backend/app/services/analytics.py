"""Aggregations behind the dashboard and analytics pages. Everything is computed from stored runs."""

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import ColumnElement, Date, Integer, cast, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.evaluation.classification import FAILURE_CATEGORIES
from app.evaluation.registry import all_metrics
from app.models import BaselineComparison, EvaluationResult, EvaluationRun, MetricResult, Project, SnapshotCase
from app.models.enums import Decision, RunStatus


@dataclass(slots=True)
class Filters:
    organization_id: uuid.UUID
    days: int = 30
    project_id: uuid.UUID | None = None
    environment: str | None = None
    provider: str | None = None
    model: str | None = None
    kind: str | None = None

    @property
    def since(self) -> datetime:
        midnight = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
        return midnight - timedelta(days=self.days - 1)

    def where(self) -> list[ColumnElement[bool]]:
        conditions: list[ColumnElement[bool]] = [
            EvaluationRun.organization_id == self.organization_id,
            EvaluationRun.created_at >= self.since,
        ]
        for column, value in (
            (EvaluationRun.project_id, self.project_id),
            (EvaluationRun.environment, self.environment),
            (EvaluationRun.provider, self.provider),
            (EvaluationRun.model, self.model),
            (EvaluationRun.kind, self.kind),
        ):
            if value is not None:
                conditions.append(column == value)
        return conditions


_TOKENS = EvaluationRun.input_tokens + EvaluationRun.output_tokens
_COMPLETED = EvaluationRun.status == RunStatus.COMPLETED


async def totals(session: AsyncSession, filters: Filters) -> dict[str, Any]:
    row = (
        await session.execute(
            select(
                func.count().label("runs"),
                func.count().filter(_COMPLETED).label("completed_runs"),
                func.avg(EvaluationRun.score).filter(_COMPLETED).label("average_score"),
                func.coalesce(func.sum(EvaluationRun.passed_cases), 0).label("passed_cases"),
                func.coalesce(func.sum(EvaluationRun.failed_cases), 0).label("failed_cases"),
                func.coalesce(func.sum(EvaluationRun.error_cases), 0).label("error_cases"),
                func.coalesce(func.sum(EvaluationRun.completed_cases), 0).label("cases"),
                func.coalesce(func.sum(_TOKENS), 0).label("tokens"),
                func.coalesce(func.sum(EvaluationRun.cost_usd), 0.0).label("cost_usd"),
                # Runs that used tokens but have no price: the cost total leaves them out, and says so.
                func.count().filter(_COMPLETED, EvaluationRun.cost_usd.is_(None), _TOKENS > 0).label("unpriced_runs"),
                (
                    func.sum(EvaluationRun.latency_avg_ms * EvaluationRun.completed_cases)
                    / func.nullif(
                        func.sum(EvaluationRun.completed_cases).filter(EvaluationRun.latency_avg_ms.is_not(None)), 0
                    )
                ).label("latency_avg_ms"),
                func.count().filter(EvaluationRun.is_demo).label("demo_runs"),
            ).where(*filters.where())
        )
    ).one()
    result = {key: float(value) if hasattr(value, "is_nan") else value for key, value in row._mapping.items()}
    decided = result["passed_cases"] + result["failed_cases"] + result["error_cases"]
    result["pass_rate"] = result["passed_cases"] / decided if decided else None
    result["regressions"] = await session.scalar(
        select(func.count())
        .select_from(BaselineComparison)
        .join(EvaluationRun, EvaluationRun.id == BaselineComparison.candidate_run_id)
        .where(BaselineComparison.decision == Decision.FAILED, *filters.where())
    )
    return result


async def daily(session: AsyncSession, filters: Filters) -> list[dict[str, Any]]:
    """One row per day, with empty days included so gaps are visible."""
    day = cast(func.timezone("UTC", EvaluationRun.created_at), Date).label("day")
    rows = await session.execute(
        select(
            day,
            func.count().label("runs"),
            func.avg(EvaluationRun.score).label("score"),
            func.sum(EvaluationRun.passed_cases).label("passed"),
            func.sum(EvaluationRun.failed_cases).label("failed"),
            func.sum(EvaluationRun.error_cases).label("error"),
            func.sum(_TOKENS).label("tokens"),
            func.sum(EvaluationRun.cost_usd).label("cost_usd"),
            func.avg(EvaluationRun.latency_avg_ms).label("latency_avg_ms"),
            func.max(EvaluationRun.latency_p95_ms).label("latency_p95_ms"),
        )
        .where(*filters.where())
        .group_by(day)
    )
    found = {row.day: row for row in rows.all()}
    series = []
    for offset in range(filters.days):
        date = (filters.since + timedelta(days=offset)).date()
        row = found.get(date)
        decided = (row.passed + row.failed + row.error) if row else 0
        series.append(
            {
                "date": date.isoformat(),
                "runs": row.runs if row else 0,
                "score": row.score if row else None,
                "pass_rate": row.passed / decided if row and decided else None,
                "passed": row.passed if row else 0,
                "failed": row.failed if row else 0,
                "error": row.error if row else 0,
                "tokens": row.tokens if row else 0,
                "cost_usd": row.cost_usd if row else None,
                "latency_avg_ms": row.latency_avg_ms if row else None,
                "latency_p95_ms": row.latency_p95_ms if row else None,
            }
        )
    return series


async def project_trends(session: AsyncSession, filters: Filters) -> list[dict[str, Any]]:
    rows = await session.execute(
        select(Project.id, Project.name, EvaluationRun.id, EvaluationRun.score, EvaluationRun.created_at)
        .join(EvaluationRun, EvaluationRun.project_id == Project.id)
        .where(*filters.where(), _COMPLETED, EvaluationRun.kind == "quality")
        .order_by(Project.name, EvaluationRun.created_at)
    )
    projects: dict[uuid.UUID, dict[str, Any]] = {}
    for project_id, name, run_id, score, created_at in rows.all():
        entry = projects.setdefault(project_id, {"id": project_id, "name": name, "points": []})
        entry["points"].append({"run_id": run_id, "score": score, "created_at": created_at})
    for entry in projects.values():
        entry["points"] = entry["points"][-20:]
    return list(projects.values())


async def breakdown(session: AsyncSession, filters: Filters, column: Any) -> list[dict[str, Any]]:
    rows = await session.execute(
        select(
            column.label("label"),
            func.count().label("runs"),
            func.avg(EvaluationRun.score).filter(_COMPLETED).label("score"),
            func.sum(EvaluationRun.passed_cases).label("passed"),
            func.sum(EvaluationRun.completed_cases).label("cases"),
            func.sum(_TOKENS).label("tokens"),
            func.sum(EvaluationRun.cost_usd).label("cost_usd"),
            func.avg(EvaluationRun.latency_avg_ms).label("latency_avg_ms"),
        )
        .where(*filters.where())
        .group_by(column)
        .order_by(func.count().desc())
        .limit(20)
    )
    return [dict(row._mapping) for row in rows.all()]


async def failure_categories(session: AsyncSession, filters: Filters) -> list[dict[str, Any]]:
    rows = await session.execute(
        select(EvaluationResult.failure_category, func.count().label("count"))
        .join(EvaluationRun, EvaluationRun.id == EvaluationResult.run_id)
        .where(*filters.where(), EvaluationResult.failure_category.is_not(None))
        .group_by(EvaluationResult.failure_category)
        .order_by(func.count().desc())
    )
    return [{"key": key, "label": FAILURE_CATEGORIES.get(key or "", key), "count": count} for key, count in rows.all()]


async def metric_averages(session: AsyncSession, filters: Filters) -> list[dict[str, Any]]:
    rows = await session.execute(
        select(
            MetricResult.metric_key,
            MetricResult.method,
            func.avg(MetricResult.score),
            func.count(MetricResult.score),
            func.sum(cast(MetricResult.passed.is_(False), Integer)),
        )
        .join(EvaluationRun, EvaluationRun.id == MetricResult.run_id)
        .where(*filters.where(), MetricResult.score.is_not(None))
        .group_by(MetricResult.metric_key, MetricResult.method)
        .order_by(func.avg(MetricResult.score))
    )
    specs = all_metrics()
    return [
        {
            "key": key,
            "name": specs[key].name if key in specs else key,
            "method": method,
            "mean": float(mean),
            "scored": scored,
            "failed": failed,
        }
        for key, method, mean, scored, failed in rows.all()
    ]


async def recent_failures(session: AsyncSession, filters: Filters, limit: int = 8) -> list[dict[str, Any]]:
    rows = await session.execute(
        select(
            EvaluationResult.id,
            EvaluationResult.run_id,
            EvaluationResult.status,
            EvaluationResult.failure_category,
            EvaluationResult.created_at,
            EvaluationRun.name.label("run_name"),
            SnapshotCase.payload["name"].astext.label("case_name"),
            func.left(SnapshotCase.payload["input"].astext, 200).label("input"),
        )
        .join(EvaluationRun, EvaluationRun.id == EvaluationResult.run_id)
        .join(SnapshotCase, SnapshotCase.id == EvaluationResult.snapshot_case_id)
        .where(*filters.where(), EvaluationResult.status.in_(["failed", "error"]))
        .order_by(EvaluationResult.created_at.desc(), EvaluationResult.position)
        .limit(limit)
    )
    return [
        {**row._mapping, "failure_label": FAILURE_CATEGORIES.get(row.failure_category, "Failed")} for row in rows.all()
    ]


async def filter_options(session: AsyncSession, organization_id: uuid.UUID) -> dict[str, list[str]]:
    result = {}
    for name in ("model", "provider", "environment"):
        column = getattr(EvaluationRun, name)
        rows = await session.scalars(
            select(column).where(EvaluationRun.organization_id == organization_id).distinct().order_by(column)
        )
        result[name] = list(rows)
    return result
