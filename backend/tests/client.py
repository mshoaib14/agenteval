"""A small API client for tests. It sends real HTTP requests to the ASGI app."""

import uuid
from typing import Any

import httpx2
from arq.worker import Worker

PASSWORD = "correct horse battery 9"


class Api:
    def __init__(self, http: httpx2.AsyncClient, token: str | None = None, org_id: str | None = None) -> None:
        self.http = http
        self.token = token
        self.org_id = org_id
        self.email = ""

    async def request(self, method: str, path: str, expect: int | None = None, **kwargs: Any) -> Any:
        headers = dict(kwargs.pop("headers", {}))
        if self.token:
            headers.setdefault("Authorization", f"Bearer {self.token}")
        if self.org_id:
            headers.setdefault("X-Organization-Id", self.org_id)
        response = await self.http.request(method, f"/api/v1{path}", headers=headers, **kwargs)
        if expect is None:
            assert response.is_success, f"{method} {path}: {response.status_code} {response.text}"
        else:
            assert response.status_code == expect, f"{method} {path}: {response.status_code} {response.text}"
        if response.headers.get("content-type", "").startswith("application/json"):
            return response.json()
        return response.text

    async def get(self, path: str, expect: int | None = None, **kwargs: Any) -> Any:
        return await self.request("GET", path, expect, **kwargs)

    async def post(self, path: str, body: Any = None, expect: int | None = None, **kwargs: Any) -> Any:
        return await self.request("POST", path, expect, json=body, **kwargs)

    async def put(self, path: str, body: Any, expect: int | None = None) -> Any:
        return await self.request("PUT", path, expect, json=body)

    async def patch(self, path: str, body: Any, expect: int | None = None) -> Any:
        return await self.request("PATCH", path, expect, json=body)

    async def delete(self, path: str, expect: int | None = None, **kwargs: Any) -> Any:
        return await self.request("DELETE", path, expect, **kwargs)

    # Shortcuts for common setup

    async def register(self, email: str, **extra: Any) -> dict[str, Any]:
        session = await self.post("/auth/register", {"email": email, "name": "Test", "password": PASSWORD, **extra})
        self.token, self.email = session["access_token"], email
        return session

    async def create_organization(self, name: str) -> str:
        self.org_id = (await self.post("/organizations", {"name": name}))["organization"]["id"]
        return self.org_id

    async def member(self, role: str) -> "Api":
        """Invite and register a new member of this organization."""
        email = f"{role}-{uuid.uuid4().hex[:10]}@example.com"
        invitation = await self.post("/invitations", {"email": email, "role": role})
        api = Api(self.http, org_id=self.org_id)
        await api.register(email, invitation_token=invitation["accept_url"].rsplit("/", 1)[1])
        return api

    async def with_key(self, *scopes: str) -> "Api":
        key = await self.post("/api-keys", {"name": "test", "scopes": list(scopes)})
        return Api(self.http, token=key["key"])

    async def project(self, name: str = "Agent", **extra: Any) -> dict[str, Any]:
        return await self.post("/projects", {"name": name, "type": "agent", **extra})

    async def version(self, project_id: str, label: str, **config: Any) -> dict[str, Any]:
        return await self.post(f"/projects/{project_id}/versions", {"label": label, "config": config})

    async def dataset(self, cases: list[dict[str, Any]], name: str = "Cases", **extra: Any) -> dict[str, Any]:
        dataset = await self.post("/datasets", {"name": name, **extra})
        for case in cases:
            await self.post(f"/datasets/{dataset['id']}/cases", case)
        return dataset

    async def profile(
        self, project: dict[str, Any], dataset: dict[str, Any], metrics: list[Any], name: str = "Gate", **extra: Any
    ) -> dict[str, Any]:
        settings = {
            "metrics": [{"key": m} if isinstance(m, str) else m for m in metrics],
            "gates": extra.pop("gates", []),
            "judge": extra.pop("judge", None),
            "execution": {"backoff_seconds": 0, **extra.pop("execution", {})},
        }
        body = {"name": name, "project_id": project["id"], "dataset_id": dataset["id"], "settings": settings, **extra}
        return await self.post("/profiles", body)

    async def run(self, profile: dict[str, Any], **extra: Any) -> dict[str, Any]:
        """Start a run, let a worker process the queue, and return the finished run."""
        run = await self.post("/runs", {"profile_id": profile["id"], **extra})
        await work()
        return await self.get(f"/runs/{run['id']}")


async def work() -> None:
    """Process everything in the queue with a real ARQ worker, then return."""
    from app.services.queue import QUEUE_NAME, get_queue
    from app.workers.main import deliver_webhook, execute_run

    worker = Worker(
        functions=[execute_run, deliver_webhook],
        redis_pool=await get_queue(),
        queue_name=QUEUE_NAME,
        burst=True,
        poll_delay=0.01,
        handle_signals=False,
        max_tries=5,
        keep_result=0,
    )
    await worker.main()
