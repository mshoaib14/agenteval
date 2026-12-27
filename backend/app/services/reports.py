"""Exports: JSON for machines, CSV for spreadsheets, JUnit XML for CI test viewers."""

import csv
import io
import json
from collections.abc import AsyncIterator
from typing import Any
from xml.sax.saxutils import escape, quoteattr

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from sqlalchemy.orm import selectinload

from app.models import EvaluationResult, EvaluationRun, SnapshotCase

_BATCH = 200


async def _rows(
    factory: async_sessionmaker[AsyncSession], run: EvaluationRun
) -> AsyncIterator[tuple[EvaluationResult, dict[str, Any]]]:
    last = 0
    while True:
        async with factory() as session:
            batch = (
                await session.execute(
                    select(EvaluationResult, SnapshotCase.payload)
                    .join(SnapshotCase, SnapshotCase.id == EvaluationResult.snapshot_case_id)
                    .where(EvaluationResult.run_id == run.id, EvaluationResult.position > last)
                    .options(selectinload(EvaluationResult.metrics))
                    .order_by(EvaluationResult.position)
                    .limit(_BATCH)
                )
            ).all()
        for result, payload in batch:
            yield result, payload
        if len(batch) < _BATCH:
            return
        last = batch[-1][0].position


def report_header(run: EvaluationRun) -> dict[str, Any]:
    return {
        "schema": "agenteval.report/v1",
        "run": {
            "id": str(run.id),
            "name": run.name,
            "kind": run.kind,
            "status": run.status,
            "is_demo": run.is_demo,
            "environment": run.environment,
            "provider": run.provider,
            "model": run.model,
            "version": run.version_label,
            "source": run.source,
            "created_at": run.created_at.isoformat(),
            "finished_at": run.finished_at.isoformat() if run.finished_at else None,
        },
        "totals": {
            "cases": run.total_cases,
            "passed": run.passed_cases,
            "failed": run.failed_cases,
            "error": run.error_cases,
            "skipped": run.skipped_cases,
            "score": run.score,
            "pass_rate": run.pass_rate,
            "latency_avg_ms": run.latency_avg_ms,
            "latency_p95_ms": run.latency_p95_ms,
            "input_tokens": run.input_tokens,
            "output_tokens": run.output_tokens,
            "estimated_cost_usd": run.cost_usd,
        },
        "gates": {"decision": run.gate_decision, "results": run.gate_results},
        "metrics": run.summary.get("metrics", []),
        "failure_categories": run.summary.get("failure_categories", {}),
        "configuration": run.config,
    }


async def json_report(factory: async_sessionmaker[AsyncSession], run: EvaluationRun) -> AsyncIterator[str]:
    header = json.dumps(report_header(run), ensure_ascii=False)
    yield header[:-1] + ', "results": ['
    first = True
    async for result, payload in _rows(factory, run):
        record = {
            "position": result.position,
            "status": result.status,
            "score": result.score,
            "case": payload,
            "output": result.output,
            "retrieved_context": result.retrieved_context,
            "tool_calls": result.tool_calls,
            "latency_ms": result.latency_ms,
            "input_tokens": result.input_tokens,
            "output_tokens": result.output_tokens,
            "estimated_cost_usd": result.cost_usd,
            "retries": result.retries,
            "failure_category": result.failure_category,
            "error": {"type": result.error_type, "message": result.error_message} if result.error_type else None,
            "metrics": [
                {
                    "key": m.metric_key,
                    "method": m.method,
                    "version": m.metric_version,
                    "score": m.score,
                    "threshold": m.threshold,
                    "passed": m.passed,
                    "reason": m.reason,
                    "judge_model": m.judge_model,
                    "judge_prompt_version": m.judge_prompt_version,
                }
                for m in result.metrics
            ],
        }
        yield ("" if first else ",") + json.dumps(record, ensure_ascii=False)
        first = False
    yield "]}"


def safe_cell(value: Any) -> Any:
    """Stop spreadsheets from running text as a formula."""
    if isinstance(value, str) and value.lstrip()[:1] in ("=", "+", "-", "@"):
        return "'" + value
    return value


async def csv_report(factory: async_sessionmaker[AsyncSession], run: EvaluationRun) -> AsyncIterator[str]:
    keys = [metric["key"] for metric in run.config["metrics"]]
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(
        ["position", "name", "status", "score", "input", "expected_output", "output", "failure_category", "error",
         "latency_ms", "input_tokens", "output_tokens", "estimated_cost_usd", "retries",
         *(f"{key}_score" for key in keys), *(f"{key}_passed" for key in keys)]
    )  # fmt: skip
    async for result, payload in _rows(factory, run):
        metrics = {m.metric_key: m for m in result.metrics}
        row = [
            result.position, payload.get("name"), result.status, result.score, payload["input"],
            payload.get("expected_output"), result.output, result.failure_category, result.error_message,
            result.latency_ms, result.input_tokens, result.output_tokens, result.cost_usd, result.retries,
            *(metrics[key].score if key in metrics else None for key in keys),
            *(metrics[key].passed if key in metrics else None for key in keys),
        ]  # fmt: skip
        writer.writerow([safe_cell(value) for value in row])
        yield buffer.getvalue()
        buffer.seek(0)
        buffer.truncate()
    if buffer.getvalue():
        yield buffer.getvalue()


def _xml(text: str) -> str:
    return escape("".join(char for char in text if char in "\t\n\r" or char >= " "))


def _attr(text: str) -> str:
    return quoteattr("".join(char for char in text if char >= " "))


async def junit_report(factory: async_sessionmaker[AsyncSession], run: EvaluationRun) -> AsyncIterator[str]:
    gates = run.gate_results
    failed_gates = sum(not gate["passed"] and gate["blocking"] for gate in gates)
    yield '<?xml version="1.0" encoding="UTF-8"?>\n<testsuites>\n'
    yield f'<testsuite name="release gates" tests="{len(gates)}" failures="{failed_gates}">\n'
    for gate in gates:
        name = _attr(f"{gate['label']} {gate['operator']} {gate['value']:g}")
        yield f'<testcase classname="gates" name={name}>'
        if not gate["passed"] and gate["blocking"]:
            yield f"<failure message={_attr(f'actual: {gate["actual"]}')}/>"
        yield "</testcase>\n"
    yield "</testsuite>\n"
    yield (
        f'<testsuite name={_attr(run.name)} tests="{run.total_cases}" failures="{run.failed_cases}" '
        f'errors="{run.error_cases}" skipped="{run.skipped_cases}">\n'
    )
    async for result, payload in _rows(factory, run):
        name = _attr(f"#{result.position} {payload.get('name') or payload['input'][:80]}")
        yield f'<testcase classname="cases" name={name} time="{(result.latency_ms or 0) / 1000:.3f}">'
        if result.status == "failed":
            reasons = "\n".join(f"{m.metric_key}: {m.reason}" for m in result.metrics if m.passed is False)
            yield f"<failure message={_attr(result.failure_category or 'failed')}>{_xml(reasons)}</failure>"
        elif result.status == "error":
            yield f"<error message={_attr(result.error_type or 'error')}>{_xml(result.error_message or '')}</error>"
        elif result.status == "skipped":
            yield "<skipped/>"
        yield "</testcase>\n"
    yield "</testsuite>\n</testsuites>\n"
