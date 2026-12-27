import uuid
from datetime import UTC, datetime, timedelta
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select

from app.api.deps import ReadCtx
from app.core.logging import get_logger
from app.models import EvaluationResult, EvaluationRun, Integration, Project, ProviderConfig, WebhookDelivery
from app.models.enums import RunStatus
from app.services import analytics as service
from app.services import run_queries
from app.services.queue import QUEUE_NAME, get_queue, worker_seen_at

router = APIRouter(tags=["Analytics"])
log = get_logger(__name__)


def _filters(
    ctx: ReadCtx,
    days: Annotated[int, Query(ge=1, le=365)] = 30,
    project_id: uuid.UUID | None = None,
    environment: Literal["development", "staging", "production"] | None = None,
    provider: Annotated[str | None, Query(max_length=20)] = None,
    model: Annotated[str | None, Query(max_length=120)] = None,
    kind: Literal["quality", "security"] | None = None,
) -> service.Filters:
    return service.Filters(ctx.org_id, days, project_id, environment, provider, model, kind)


Filtered = Annotated[service.Filters, Depends(_filters)]


@router.get("/dashboard")
async def dashboard(ctx: ReadCtx, filters: Filtered) -> dict[str, Any]:
    recent = list(
        await ctx.session.scalars(ctx.repo.select(EvaluationRun).order_by(EvaluationRun.created_at.desc()).limit(8))
    )
    projects = await ctx.session.scalar(select(func.count()).where(Project.organization_id == ctx.org_id))
    return {
        "projects": projects,
        "totals": await service.totals(ctx.session, filters),
        "daily": await service.daily(ctx.session, filters),
        "project_trends": await service.project_trends(ctx.session, filters),
        "recent_runs": await run_queries.summaries(ctx.session, recent),
        "recent_failures": await service.recent_failures(ctx.session, filters),
    }


@router.get("/analytics")
async def analytics(ctx: ReadCtx, filters: Filtered) -> dict[str, Any]:
    return {
        "totals": await service.totals(ctx.session, filters),
        "daily": await service.daily(ctx.session, filters),
        "by_model": await service.breakdown(ctx.session, filters, EvaluationRun.model),
        "by_provider": await service.breakdown(ctx.session, filters, EvaluationRun.provider),
        "by_environment": await service.breakdown(ctx.session, filters, EvaluationRun.environment),
        "failure_categories": await service.failure_categories(ctx.session, filters),
        "metrics": await service.metric_averages(ctx.session, filters),
        "options": await service.filter_options(ctx.session, ctx.org_id),
    }


@router.get("/system/status", summary="Worker health, throughput and connection status")
async def system_status(ctx: ReadCtx) -> dict[str, Any]:
    now = datetime.now(UTC)
    worker: dict[str, Any] = {"status": "unknown", "last_seen": None, "queue_depth": None}
    try:
        seen = await worker_seen_at()
        worker = {
            "status": "healthy" if seen else "offline",
            "last_seen": seen,
            "queue_depth": await (await get_queue()).zcard(QUEUE_NAME),
        }
    except Exception:
        log.exception("worker_status_failed")
        worker["status"] = "queue_unreachable"

    async def cases_since(delta: timedelta) -> int:
        return (
            await ctx.session.scalar(
                select(func.count()).where(
                    EvaluationResult.organization_id == ctx.org_id, EvaluationResult.created_at >= now - delta
                )
            )
            or 0
        )

    statuses = await ctx.session.execute(
        select(EvaluationRun.status, func.count())
        .where(
            EvaluationRun.organization_id == ctx.org_id,
            EvaluationRun.status.in_([RunStatus.QUEUED, RunStatus.RUNNING]),
        )
        .group_by(EvaluationRun.status)
    )
    active = {status: count for status, count in statuses.all()}
    rows: list[ProviderConfig | Integration] = [
        *await ctx.session.scalars(ctx.repo.select(ProviderConfig).order_by(ProviderConfig.name)),
        *await ctx.session.scalars(ctx.repo.select(Integration).order_by(Integration.name)),
    ]
    failed_deliveries = await ctx.session.scalar(
        select(func.count()).where(
            WebhookDelivery.organization_id == ctx.org_id,
            WebhookDelivery.status == "failed",
            WebhookDelivery.created_at >= now - timedelta(days=1),
        )
    )
    return {
        "worker": worker,
        "active_runs": {"queued": active.get("queued", 0), "running": active.get("running", 0)},
        "throughput": {
            "cases_last_hour": await cases_since(timedelta(hours=1)),
            "cases_last_day": await cases_since(timedelta(days=1)),
        },
        "connections": [
            {"name": row.name, "kind": row.kind, "status": row.status, "last_checked_at": row.last_checked_at}
            for row in rows
        ],
        "failed_webhook_deliveries_last_day": failed_deliveries,
    }
