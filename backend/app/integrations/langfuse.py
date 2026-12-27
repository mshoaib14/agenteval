"""Exports finished runs to Langfuse: one trace per case over OTLP/JSON, plus one score per metric."""

import hashlib
import json
from dataclasses import dataclass
from typing import Any

import httpx2
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models import EvaluationResult, EvaluationRun, SnapshotCase
from app.providers.base import ProviderError
from app.utils.outbound import guarded_client

DEFAULT_HOST = "https://cloud.langfuse.com"
_BATCH = 50


@dataclass(slots=True)
class LangfuseClient:
    public_key: str
    secret_key: str
    host: str = DEFAULT_HOST

    def _client(self) -> httpx2.AsyncClient:
        client = guarded_client(timeout=30, headers={"x-langfuse-ingestion-version": "4"})
        client.auth = httpx2.BasicAuth(self.public_key, self.secret_key)
        client.base_url = httpx2.URL(self.host.rstrip("/") + "/")
        return client

    async def validate(self) -> str:
        async with self._client() as client:
            response = await _send(client, "GET", "api/public/projects")
        projects = response.json().get("data", [])
        return f"Connected to project {projects[0]['name']}." if projects else "Keys accepted."

    async def export_run(self, session: AsyncSession, run: EvaluationRun) -> int:
        """Send every case of a run. Trace ids are derived from the run, so a repeat export overwrites."""
        exported, last = 0, 0
        async with self._client() as client:
            while True:
                rows = (
                    await session.execute(
                        select(EvaluationResult, SnapshotCase.payload)
                        .join(SnapshotCase, SnapshotCase.id == EvaluationResult.snapshot_case_id)
                        .where(EvaluationResult.run_id == run.id, EvaluationResult.position > last)
                        .options(selectinload(EvaluationResult.metrics))
                        .order_by(EvaluationResult.position)
                        .limit(_BATCH)
                    )
                ).all()
                if not rows:
                    return exported
                spans = [span for result, payload in rows for span in _spans(run, result, payload)]
                scores = [score for result, _ in rows for score in _scores(run, result)]
                await _send(client, "POST", "api/public/otel/v1/traces", json=_envelope(spans))
                if scores:
                    await _send(client, "POST", "api/public/scores", json=scores)
                exported += len(rows)
                last = rows[-1][0].position


async def _send(client: httpx2.AsyncClient, method: str, path: str, **kwargs: Any) -> httpx2.Response:
    try:
        response = await client.request(method, path, **kwargs)
    except httpx2.HTTPError as exc:
        raise ProviderError("connection", f"Could not reach Langfuse: {exc}") from exc
    if response.status_code in (401, 403):
        raise ProviderError("auth", "Langfuse rejected the keys.")
    if response.status_code >= 300 or response.status_code == 207:
        raise ProviderError("bad_request", f"Langfuse answered {response.status_code}: {response.text[:300]}")
    return response


def trace_id_for(run: EvaluationRun, position: int) -> str:
    return hashlib.sha256(f"{run.id}:{position}".encode()).hexdigest()[:32]


def _attribute(key: str, value: Any) -> dict[str, Any]:
    encoded: dict[str, Any]
    if isinstance(value, bool):
        encoded = {"boolValue": value}
    elif isinstance(value, int):
        encoded = {"intValue": str(value)}
    elif isinstance(value, float):
        encoded = {"doubleValue": value}
    else:
        encoded = {"stringValue": value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)}
    return {"key": key, "value": encoded}


def _spans(run: EvaluationRun, result: EvaluationResult, payload: dict[str, Any]) -> list[dict[str, Any]]:
    trace_id = trace_id_for(run, result.position)
    end = int(result.created_at.timestamp() * 1_000_000_000)
    start = end - int((result.latency_ms or 0) * 1_000_000)
    root_id = trace_id[:16]
    root = {
        "traceId": trace_id,
        "spanId": root_id,
        "name": payload.get("name") or f"case {result.position}",
        "kind": 1,
        "startTimeUnixNano": str(start),
        "endTimeUnixNano": str(end),
        "attributes": [
            _attribute("langfuse.trace.name", f"{run.name} #{result.position}"),
            _attribute("langfuse.trace.tags", ["agenteval", run.kind]),
            _attribute("langfuse.environment", run.environment),
            _attribute("langfuse.observation.type", "generation"),
            _attribute("langfuse.observation.model.name", run.model),
            _attribute("langfuse.observation.input", payload.get("input", "")),
            _attribute("langfuse.observation.output", result.output or result.error_message or ""),
            _attribute(
                "langfuse.observation.usage_details", {"input": result.input_tokens, "output": result.output_tokens}
            ),
            _attribute("langfuse.trace.metadata.agenteval_run_id", str(run.id)),
            _attribute("langfuse.trace.metadata.agenteval_status", result.status),
        ],
    }
    spans = [root]
    for index, step in enumerate(result.trace, start=1):
        step_start = start + int(step["offset_ms"] * 1_000_000)
        spans.append(
            {
                "traceId": trace_id,
                "spanId": hashlib.sha256(f"{trace_id}:{index}".encode()).hexdigest()[:16],
                "parentSpanId": root_id,
                "name": f"{step['type']}: {step['name']}",
                "kind": 1,
                "startTimeUnixNano": str(step_start),
                "endTimeUnixNano": str(step_start + int(step["duration_ms"] * 1_000_000)),
                "attributes": [_attribute("langfuse.observation.metadata", step["details"])],
            }
        )
    return spans


def _scores(run: EvaluationRun, result: EvaluationResult) -> list[dict[str, Any]]:
    trace_id = trace_id_for(run, result.position)
    return [
        {
            "id": f"{trace_id}-{metric.metric_key}",
            "traceId": trace_id,
            "name": metric.metric_key,
            "value": metric.score,
            "dataType": "NUMERIC",
            "comment": f"[{metric.method}] {metric.reason}"[:500],
            "environment": run.environment,
            "timestamp": result.created_at.isoformat(),
        }
        for metric in result.metrics
        if metric.score is not None
    ]


def _envelope(spans: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "resourceSpans": [
            {
                "resource": {"attributes": [_attribute("service.name", "agenteval")]},
                "scopeSpans": [{"scope": {"name": "agenteval"}, "spans": spans}],
            }
        ]
    }
