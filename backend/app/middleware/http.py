"""Pure ASGI middleware: request ids and logging, security headers, body limits and rate limiting."""

import json
import time
import uuid
from typing import Any

import structlog
from redis.asyncio import Redis
from redis.exceptions import RedisError
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core.config import get_settings
from app.core.logging import get_logger
from app.core.security import hash_token

log = get_logger("app.http")

_SECURITY_HEADERS = {
    b"x-content-type-options": b"nosniff",
    b"x-frame-options": b"DENY",
    b"referrer-policy": b"no-referrer",
    b"cross-origin-resource-policy": b"same-site",
}
_API_CSP = b"default-src 'none'; frame-ancestors 'none'"


async def _reject(send: Send, status: int, code: str, message: str, headers: dict[str, str] | None = None) -> None:
    request_id = structlog.contextvars.get_contextvars().get("request_id")
    body = json.dumps({"error": {"code": code, "message": message, "details": None, "request_id": request_id}})
    raw = [(b"content-type", b"application/json"), (b"content-length", str(len(body.encode())).encode())]
    raw += [(key.encode(), value.encode()) for key, value in (headers or {}).items()]
    await send({"type": "http.response.start", "status": status, "headers": raw})
    await send({"type": "http.response.body", "body": body.encode()})


class RequestContextMiddleware:
    """Outermost: assigns the request id, adds security headers and logs each request once."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        structlog.contextvars.clear_contextvars()
        request_id = uuid.uuid4().hex
        structlog.contextvars.bind_contextvars(request_id=request_id)
        started, status = time.perf_counter(), 500

        async def wrapped(message: Message) -> None:
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
                headers = list(message.get("headers", []))
                present = {name.lower() for name, _ in headers}
                # The docs page sets its own content policy, which is kept.
                extra = {**_SECURITY_HEADERS, b"content-security-policy": _API_CSP}
                if get_settings().environment == "production":
                    extra[b"strict-transport-security"] = b"max-age=31536000; includeSubDomains"
                headers += [(name, value) for name, value in extra.items() if name not in present]
                headers.append((b"x-request-id", request_id.encode()))
                message = {**message, "headers": headers}
            await send(message)

        try:
            await self.app(scope, receive, wrapped)
        finally:
            if not scope["path"].startswith("/api/v1/health"):
                route = scope.get("route")
                log.info(
                    "request",
                    method=scope["method"],
                    # The route template, because raw paths can hold tokens (invitation links).
                    route=getattr(route, "path", "unmatched"),
                    status=status,
                    duration_ms=round((time.perf_counter() - started) * 1000, 1),
                )


class BodyLimitMiddleware:
    """Enforces the size limit on the bytes received, not only on the declared length."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        limit = get_settings().max_request_bytes
        declared = dict(scope["headers"]).get(b"content-length", b"0")
        if not declared.isdigit() or int(declared) > limit:
            await _reject(send, 413, "request_too_large", f"Requests are limited to {limit // 1024 // 1024} MB.")
            return
        received, started, rejected = 0, False, False

        async def limited_receive() -> Message:
            nonlocal received, rejected
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > limit and not started:
                    rejected = True
                    await _reject(send, 413, "request_too_large", "The request body is too large.")
                    return {"type": "http.disconnect"}
            return message

        async def tracked_send(message: Message) -> None:
            nonlocal started
            if rejected:
                return
            started = True
            await send(message)

        try:
            await self.app(scope, limited_receive, tracked_send)
        except Exception:
            if not rejected:
                raise


class RateLimitMiddleware:
    """Fixed one-minute windows in Redis: strict per address on sign-in routes, per caller elsewhere.

    If Redis is unreachable, requests are allowed and the failure is logged.
    """

    _STRICT = ("/api/v1/auth/login", "/api/v1/auth/register", "/api/v1/auth/password", "/api/v1/auth/demo")

    def __init__(self, app: ASGIApp) -> None:
        self.app = app
        self._redis: Redis | None = None

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        path = scope.get("path", "")
        if scope["type"] != "http" or not path.startswith("/api/v1") or path.startswith("/api/v1/health"):
            await self.app(scope, receive, send)
            return
        settings = get_settings()
        headers = dict(scope["headers"])
        address = scope["client"][0] if scope.get("client") else "unknown"
        if settings.trust_proxy_headers and (forwarded := headers.get(b"x-forwarded-for")):
            address = forwarded.decode("latin-1").split(",")[-1].strip()
        if path in self._STRICT:
            key, limit = f"auth:{address}", settings.auth_rate_limit_per_minute
        else:
            token = headers.get(b"authorization")
            caller = hash_token(token.decode("latin-1"))[:32] if token else address
            key, limit = f"api:{caller}", settings.rate_limit_per_minute
        count = await self._increment(key)
        if count > limit:
            await _reject(
                send, 429, "rate_limited", "Too many requests. Wait a minute and try again.", {"retry-after": "60"}
            )
            return
        await self.app(scope, receive, send)

    async def _increment(self, key: str) -> int:
        if self._redis is None:
            self._redis = Redis.from_url(get_settings().redis_url, socket_timeout=1, socket_connect_timeout=1)
        name = f"agenteval:rate:{key}:{int(time.time() // 60)}"
        try:
            pipeline: Any = self._redis.pipeline()
            pipeline.incr(name)
            pipeline.expire(name, 120)
            return int((await pipeline.execute())[0])
        except (RedisError, OSError):
            log.warning("rate_limiter_unavailable")
            return 0
