"""Reports finished runs to GitHub as commit statuses."""

from typing import Any

import httpx2

from app.core.config import get_settings
from app.models import EvaluationRun
from app.models.enums import Decision, RunStatus
from app.providers.base import ProviderError
from app.utils.outbound import guarded_client

API = "https://api.github.com"


class GitHubClient:
    def __init__(self, token: str) -> None:
        self._headers = {
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "AgentEval/1.0",
        }

    async def _call(self, method: str, path: str, **kwargs: Any) -> Any:
        async with guarded_client(timeout=20, headers=self._headers) as client:
            try:
                response = await client.request(method, API + path, **kwargs)
            except httpx2.HTTPError as exc:
                raise ProviderError("connection", f"Could not reach GitHub: {exc}") from exc
        if response.status_code == 401:
            raise ProviderError("auth", "GitHub rejected the token.")
        if response.status_code in (403, 404):
            raise ProviderError(
                "auth", "The token cannot access that repository. It needs the Commit statuses permission."
            )
        if response.status_code >= 300:
            raise ProviderError("bad_request", f"GitHub answered {response.status_code}.")
        return response.json()

    async def validate(self, repository: str | None) -> str:
        if repository:
            data = await self._call("GET", f"/repos/{repository}")
            return f"Token can read {data['full_name']}."
        data = await self._call("GET", "/user")
        return f"Token accepted for {data['login']}."

    async def report(self, run: EvaluationRun, *, regressed: bool = False) -> None:
        repository, sha = run.source["repository"], run.source["commit_sha"]
        await self._call("POST", f"/repos/{repository}/statuses/{sha}", json=status_payload(run, regressed=regressed))


def status_payload(run: EvaluationRun, *, regressed: bool = False) -> dict[str, str]:
    if run.status != RunStatus.COMPLETED:
        state, text = "error", f"Run {run.status}"
    else:
        state = "failure" if regressed or run.gate_decision == Decision.FAILED else "success"
        score = f"{run.score:.2f}" if run.score is not None else "n/a"
        text = (
            f"{run.passed_cases}/{run.total_cases} cases passed, score {score}, gates {run.gate_decision or 'not set'}"
        )
        if regressed:
            text += ", regression against the baseline"
    return {
        "state": state,
        "description": text[:140],
        "context": f"agenteval/{run.name}"[:200],
        "target_url": f"{get_settings().public_url}/evaluations/{run.id}",
    }
