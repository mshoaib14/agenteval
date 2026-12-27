from fastapi import APIRouter, Response
from sqlalchemy import text

from app.api.deps import Session
from app.core.config import get_settings
from app.core.logging import get_logger
from app.services.queue import get_queue

router = APIRouter(tags=["Health"])
log = get_logger(__name__)


@router.get("/health", summary="Liveness")
async def live() -> dict[str, str]:
    return {"status": "ok"}


@router.get("/health/ready", summary="Readiness: checks PostgreSQL and Redis")
async def ready(session: Session, response: Response) -> dict[str, str]:
    checks = {}
    try:
        await session.execute(text("SELECT 1"))
        checks["database"] = "ok"
    except Exception:
        log.exception("readiness_database_failed")
        checks["database"] = "unavailable"
    try:
        await (await get_queue()).ping()
        checks["redis"] = "ok"
    except Exception:
        log.exception("readiness_redis_failed")
        checks["redis"] = "unavailable"
    healthy = all(value == "ok" for value in checks.values())
    response.status_code = 200 if healthy else 503
    return {"status": "ok" if healthy else "degraded", **checks}


@router.get("/config", summary="Public settings the web app needs before sign-in")
async def public_config() -> dict[str, bool]:
    settings = get_settings()
    return {"demo_mode": settings.demo_mode, "registration_enabled": settings.registration_enabled}
