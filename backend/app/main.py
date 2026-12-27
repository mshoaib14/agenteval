"""FastAPI application."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

import structlog
from fastapi import FastAPI, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
from starlette.exceptions import HTTPException

from app.api.docs import router as docs_router
from app.api.v1.router import router
from app.core.config import get_settings
from app.core.exceptions import AppError
from app.core.logging import configure_logging, get_logger
from app.core.telemetry import configure_telemetry
from app.db.session import dispose_engine, session_factory
from app.middleware.http import BodyLimitMiddleware, RateLimitMiddleware, RequestContextMiddleware
from app.schemas.common import ErrorResponse
from app.services.catalog import sync_metric_definitions
from app.services.queue import close_queue

log = get_logger(__name__)

DESCRIPTION = """
Test AI systems before they reach production.

Authenticate with `Authorization: Bearer <token>`, where the token is an access token from `/auth/login` or an
API key that starts with `aev_`. User tokens also need the `X-Organization-Id` header; API keys already belong
to one organization.

Errors always have the shape `{"error": {"code", "message", "details", "request_id"}}`.
"""


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    async with session_factory()() as session:
        await sync_metric_definitions(session)
    yield
    await close_queue()
    await dispose_engine()


def _error(status: int, code: str, message: str, details: Any = None) -> JSONResponse:
    request_id = structlog.contextvars.get_contextvars().get("request_id")
    body = {"error": {"code": code, "message": message, "details": details, "request_id": request_id}}
    return JSONResponse(jsonable_encoder(body), status_code=status)


async def _app_error(_: Request, exc: AppError) -> JSONResponse:
    return _error(exc.status_code, exc.code, exc.message, exc.details)


async def _validation_error(_: Request, exc: RequestValidationError) -> JSONResponse:
    # The rejected input is left out: it may hold a password or key.
    details = [
        {"field": ".".join(str(part) for part in error["loc"][1:]) or str(error["loc"][0]), "message": error["msg"]}
        for error in exc.errors()
    ]
    summary = "; ".join(f"{item['field']}: {item['message']}" for item in details[:3])
    return _error(422, "validation_error", summary or "The request is invalid.", details)


async def _http_error(_: Request, exc: HTTPException) -> JSONResponse:
    return _error(exc.status_code, "http_error", str(exc.detail))


async def _unexpected(_: Request, exc: Exception) -> JSONResponse:
    log.error("unhandled_error", exc_info=exc)
    return _error(500, "internal_error", "Something went wrong on our side. The request id helps us find it.")


def create_app() -> FastAPI:
    configure_logging()
    configure_telemetry("api")
    settings = get_settings()
    app = FastAPI(
        title="AgentEval API",
        version="1.0.0",
        description=DESCRIPTION,
        docs_url=None,
        redoc_url=None,
        openapi_url="/api/openapi.json",
        lifespan=lifespan,
        responses={code: {"model": ErrorResponse} for code in (400, 401, 403, 404, 409, 422, 429)},
    )
    app.include_router(router)
    app.include_router(docs_router)
    app.add_exception_handler(AppError, _app_error)  # type: ignore[arg-type]
    app.add_exception_handler(RequestValidationError, _validation_error)  # type: ignore[arg-type]
    app.add_exception_handler(HTTPException, _http_error)  # type: ignore[arg-type]
    app.add_exception_handler(Exception, _unexpected)

    # Added last runs first.
    app.add_middleware(BodyLimitMiddleware)
    app.add_middleware(RateLimitMiddleware)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
        allow_headers=["Authorization", "Content-Type", "X-Organization-Id", "Idempotency-Key"],
        expose_headers=["X-Request-Id", "Content-Disposition"],
    )
    app.add_middleware(RequestContextMiddleware)
    FastAPIInstrumentor.instrument_app(app, excluded_urls="api/v1/health")
    return app


app = create_app()
