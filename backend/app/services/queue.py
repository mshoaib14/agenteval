"""Hands work to the ARQ worker and keeps a durable record of it."""

from arq import create_pool
from arq.connections import ArqRedis, RedisSettings
from redis.exceptions import RedisError
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.logging import get_logger
from app.models import BackgroundJob, EvaluationRun, WebhookDelivery

log = get_logger(__name__)
QUEUE_NAME = "agenteval:jobs"
WORKER_HEARTBEAT_KEY = "agenteval:worker-heartbeat"
_pool: ArqRedis | None = None


async def get_queue() -> ArqRedis:
    global _pool
    if _pool is None:
        settings = RedisSettings.from_dsn(get_settings().redis_url)
        settings.conn_retries = 1
        _pool = await create_pool(settings, default_queue_name=QUEUE_NAME)
    return _pool


async def close_queue() -> None:
    global _pool
    if _pool is not None:
        await _pool.aclose()
        _pool = None


async def enqueue_run(session: AsyncSession, run: EvaluationRun) -> None:
    """Queue a committed run. If Redis is down the run stays queued and the sweeper retries it."""
    attempt = await session.scalar(select(func.count()).where(BackgroundJob.run_id == run.id)) or 0
    job_id = f"run:{run.id}:{attempt + 1}"
    session.add(
        BackgroundJob(organization_id=run.organization_id, type="evaluation_run", queue_job_id=job_id, run_id=run.id)
    )
    await session.commit()
    await _enqueue("execute_run", str(run.id), job_id, job_id=job_id)


async def enqueue_delivery(delivery: WebhookDelivery) -> None:
    await _enqueue("deliver_webhook", str(delivery.id), job_id=f"webhook:{delivery.id}")


async def _enqueue(function: str, *args: str, job_id: str) -> None:
    try:
        queue = await get_queue()
        await queue.enqueue_job(function, *args, _job_id=job_id)
    except (RedisError, OSError):
        log.exception("enqueue_failed", function=function, job_id=job_id)


async def worker_seen_at() -> str | None:
    value = await (await get_queue()).get(WORKER_HEARTBEAT_KEY)
    return value.decode() if value else None
