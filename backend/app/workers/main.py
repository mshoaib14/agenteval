"""ARQ worker. Start with: arq app.workers.main.WorkerSettings"""

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any, ClassVar

from arq import Retry, cron
from arq.connections import RedisSettings
from arq.jobs import Job, JobStatus
from sqlalchemy import delete, select, update

from app.core.config import get_settings
from app.core.logging import configure_logging, get_logger
from app.core.telemetry import configure_telemetry
from app.db.session import dispose_engine, session_factory
from app.evaluation.engine import EvaluationEngine
from app.models import BackgroundJob, EvaluationRun, RefreshSession
from app.models.enums import RunStatus
from app.services.notifications import after_run, deliver
from app.services.queue import QUEUE_NAME, WORKER_HEARTBEAT_KEY, close_queue, enqueue_run

log = get_logger(__name__)


async def _job(queue_job_id: str, **values: Any) -> None:
    async with session_factory()() as session:
        await session.execute(update(BackgroundJob).where(BackgroundJob.queue_job_id == queue_job_id).values(**values))
        await session.commit()


async def execute_run(ctx: dict[str, Any], run_id: str, queue_job_id: str) -> str | None:
    await _job(queue_job_id, status="running", started_at=datetime.now(UTC), attempts=BackgroundJob.attempts + 1)
    engine = EvaluationEngine(session_factory())
    status = await engine.execute(uuid.UUID(run_id))
    if status is None:
        await _job(queue_job_id, status="skipped", finished_at=datetime.now(UTC))
        return None
    await after_run(session_factory(), uuid.UUID(run_id))
    await _job(queue_job_id, status="finished", finished_at=datetime.now(UTC))
    return status.value


async def deliver_webhook(ctx: dict[str, Any], delivery_id: str) -> None:
    if not await deliver(session_factory(), uuid.UUID(delivery_id)):
        raise Retry(defer=timedelta(seconds=10 * 3 ** (ctx["job_try"] - 1)))


async def heartbeat(ctx: dict[str, Any]) -> None:
    await ctx["redis"].set(WORKER_HEARTBEAT_KEY, datetime.now(UTC).isoformat(), ex=90)


async def recover_runs(ctx: dict[str, Any]) -> None:
    """Re-queue runs whose worker died and runs whose queue entry was lost."""
    settings = get_settings()
    now = datetime.now(UTC)
    stale = now - timedelta(seconds=settings.run_stale_after_seconds)
    async with session_factory()() as session:
        runs = list(
            await session.scalars(
                select(EvaluationRun).where(
                    ((EvaluationRun.status == RunStatus.RUNNING) & (EvaluationRun.heartbeat_at < stale))
                    | (
                        (EvaluationRun.status == RunStatus.QUEUED)
                        & (EvaluationRun.created_at < now - timedelta(seconds=60))
                    )
                )
            )
        )
        for run in runs:
            jobs = list(
                await session.scalars(
                    select(BackgroundJob).where(BackgroundJob.run_id == run.id).order_by(BackgroundJob.created_at)
                )
            )
            if jobs:
                queued = await Job(jobs[-1].queue_job_id, ctx["redis"], QUEUE_NAME).status()
                if queued in (JobStatus.queued, JobStatus.deferred):
                    continue
                # Its worker is gone. An open job would also hold back the verdict a pipeline waits for.
                for job in jobs:
                    if job.finished_at is None:
                        job.status, job.finished_at = "lost", now
            if run.cancel_requested:
                run.status, run.finished_at = RunStatus.CANCELLED, now
                await session.commit()
            elif len(jobs) >= settings.run_max_attempts:
                run.status, run.finished_at = RunStatus.FAILED, now
                run.error = f"The worker stopped {len(jobs)} times while processing this run."
                await session.commit()
                await after_run(session_factory(), run.id)
            else:
                log.warning("run_requeued", run_id=str(run.id), previous_status=run.status)
                await enqueue_run(session, run)


async def clean_up(ctx: dict[str, Any]) -> None:
    cutoff = datetime.now(UTC) - timedelta(days=1)
    async with session_factory()() as session:
        await session.execute(delete(RefreshSession).where(RefreshSession.expires_at < cutoff))
        await session.commit()


async def startup(ctx: dict[str, Any]) -> None:
    configure_logging()
    configure_telemetry("worker")
    await heartbeat(ctx)


async def shutdown(ctx: dict[str, Any]) -> None:
    await close_queue()
    await dispose_engine()


class WorkerSettings:
    functions: ClassVar[list[Any]] = [execute_run, deliver_webhook]
    cron_jobs: ClassVar[list[Any]] = [
        cron(heartbeat, second={0, 30}, unique=False),
        cron(recover_runs, second={15}),
        cron(clean_up, hour={3}, minute={17}, second={0}),
    ]
    on_startup = startup
    on_shutdown = shutdown
    queue_name = QUEUE_NAME
    redis_settings = RedisSettings.from_dsn(get_settings().redis_url)
    max_jobs = get_settings().worker_max_jobs
    job_timeout = get_settings().run_timeout_seconds
    max_tries = 5
    keep_result = 60
    # How often `arq --check`, the container health check, gets a fresh answer.
    health_check_interval = 30
