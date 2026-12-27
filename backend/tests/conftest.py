"""Shared fixtures.

Tests run against real PostgreSQL and Redis. Each xdist worker gets its own database, built by the Alembic
migrations, and its own Redis database. Tests isolate themselves by creating a new user and organization.
No test calls a paid service: providers are stood in for by the local server in tests/fakes.py.
"""

import asyncio
import os
import subprocess
import sys
import uuid
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import asyncpg
import pytest

_worker = os.environ.get("PYTEST_XDIST_WORKER", "gw0")
_ADMIN_URL = os.environ.get("TEST_POSTGRES_URL", "postgresql://agenteval:agenteval@localhost:5432/agenteval")
_REDIS = os.environ.get("TEST_REDIS_URL", "redis://localhost:6379")
_DATABASE = f"agenteval_test_{_worker}"
_DATABASE_URL = _ADMIN_URL.rsplit("/", 1)[0] + f"/{_DATABASE}"

# Set before anything imports app.*, because settings are read once.
os.environ.update(
    {
        "AGENTEVAL_ENVIRONMENT": "test",
        "AGENTEVAL_DATABASE_URL": _DATABASE_URL.replace("postgresql://", "postgresql+asyncpg://"),
        "AGENTEVAL_REDIS_URL": f"{_REDIS}/{int(_worker.removeprefix('gw')) + 1}",
        "AGENTEVAL_AUTH_RATE_LIMIT_PER_MINUTE": "100000",
        "AGENTEVAL_RATE_LIMIT_PER_MINUTE": "1000000",
        "AGENTEVAL_OUTBOUND_PRIVATE_HOSTS": "127.0.0.1",
        "AGENTEVAL_DEMO_MODE": "true",
        "AGENTEVAL_LOG_LEVEL": "WARNING",
    }
)

import httpx2  # noqa: E402

from tests.client import Api  # noqa: E402
from tests.fakes import FakeServices  # noqa: E402


@pytest.fixture(scope="session")
def database() -> None:
    async def create() -> None:
        connection = await asyncpg.connect(_ADMIN_URL)
        await connection.execute(f'DROP DATABASE IF EXISTS "{_DATABASE}" WITH (FORCE)')
        await connection.execute(f'CREATE DATABASE "{_DATABASE}"')
        await connection.close()

    asyncio.run(create())
    subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], cwd=Path(__file__).parent.parent, check=True)


@pytest.fixture(scope="session")
async def app(database: None) -> AsyncIterator[Any]:
    from app.main import app as application
    from app.services.queue import get_queue

    await (await get_queue()).flushdb()
    async with application.router.lifespan_context(application):
        yield application


@pytest.fixture
async def http(app: Any) -> AsyncIterator[httpx2.AsyncClient]:
    transport = httpx2.ASGITransport(app=app)
    async with httpx2.AsyncClient(transport=transport, base_url="http://test") as client:
        yield client


@pytest.fixture
async def anonymous(http: httpx2.AsyncClient) -> Api:
    return Api(http)


@pytest.fixture
async def owner(http: httpx2.AsyncClient) -> Api:
    """A new user who owns a new organization."""
    api = Api(http)
    await api.register(f"owner-{uuid.uuid4().hex[:10]}@example.com")
    await api.create_organization("Acme")
    return api


@pytest.fixture
async def other_owner(http: httpx2.AsyncClient) -> Api:
    api = Api(http)
    await api.register(f"other-{uuid.uuid4().hex[:10]}@example.com")
    await api.create_organization("Globex")
    return api


@pytest.fixture(scope="session")
async def fakes() -> AsyncIterator[FakeServices]:
    services = FakeServices()
    await services.start()
    yield services
    await services.stop()


@pytest.fixture(autouse=True)
def _forget_requests(request: pytest.FixtureRequest) -> None:
    if "fakes" in request.fixturenames:
        request.getfixturevalue("fakes").reset()
