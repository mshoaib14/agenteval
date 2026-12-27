"""Orchestration: queueing, results, cancellation, retries, recovery, exports and CI."""

import asyncio
import csv
import io
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any
from xml.etree import ElementTree

import pytest
from sqlalchemy import select, update

from app.db.session import session_factory
from app.evaluation import engine as engine_module
from app.evaluation.engine import EvaluationEngine
from app.evaluation.runners import ReferenceTarget
from app.models import BackgroundJob, EvaluationResult, EvaluationRun, Organization
from app.providers.base import ProviderError
from app.services.queue import get_queue
from app.workers import main as worker_main
from tests.client import Api, work

CONTEXT = [{"id": "leave", "text": "Employees receive 25 days of annual leave."}]
CASES = [
    {"name": "good", "input": "How many days of annual leave?", "context": CONTEXT, "criteria": {"must_include": ["25 days"]}},
    {"name": "bad", "input": "How many days of annual leave?", "context": CONTEXT, "criteria": {"must_include": ["30 days"]}},
    {"name": "=2+5", "input": "=cmd()", "context": CONTEXT},
]  # fmt: skip


async def _setup(api: Api, cases: list[dict[str, Any]] = CASES, **profile: Any) -> dict[str, Any]:
    project = await api.project()
    dataset = await api.dataset(cases)
    return await api.profile(project, dataset, ["instruction_adherence"], **profile)


async def test_full_run(owner: Api) -> None:
    profile = await _setup(owner, gates=[{"metric": "pass_rate", "operator": ">=", "value": 0.9}])
    started = await owner.post("/runs", {"profile_id": profile["id"]}, 202)
    assert started["status"] == "queued" and started["strip"] == "..."
    await work()
    run = await owner.get(f"/runs/{started['id']}")
    assert run["status"] == "completed" and run["strip"] == "pfs"
    assert (run["passed_cases"], run["failed_cases"], run["skipped_cases"]) == (1, 1, 1)
    # Skipped cases do not count for or against the pass rate.
    assert run["pass_rate"] == 0.5 and run["score"] == 0.5
    assert run["gate_decision"] == "failed" and run["gate_results"][0]["actual"] == 0.5
    assert run["cost_usd"] > 0 and run["latency_p95_ms"] > 0

    failed = await owner.get(f"/runs/{run['id']}/results", params={"status": "failed"})
    assert failed["total"] == 1 and failed["items"][0]["failure_category"] == "instruction_violation"
    detail = await owner.get(f"/runs/{run['id']}/results/{failed['items'][0]['id']}")
    assert detail["case"]["criteria"]["must_include"] == ["30 days"]
    assert detail["output"] == "Employees receive 25 days of annual leave [leave]."
    assert detail["metrics"][0]["method"] == "deterministic" and "30 days" in detail["metrics"][0]["reason"]
    assert detail["trace"][-1]["type"] == "llm"
    assert detail["previous_id"] and detail["next_id"]
    by_metric = await owner.get(f"/runs/{run['id']}/results", params={"failed_metric": "instruction_adherence"})
    assert by_metric["total"] == 1


async def test_run_is_not_affected_by_later_dataset_edits(owner: Api) -> None:
    profile = await _setup(owner)
    run = await owner.post("/runs", {"profile_id": profile["id"]})
    case = (await owner.get(f"/datasets/{profile['dataset_id']}/cases"))["items"][0]
    await owner.delete(f"/datasets/{profile['dataset_id']}/cases/{case['id']}")
    await work()
    assert (await owner.get(f"/runs/{run['id']}"))["strip"] == "pfs"


async def test_idempotency_key(owner: Api) -> None:
    profile = await _setup(owner)
    headers = {"Idempotency-Key": uuid.uuid4().hex}
    body = {"profile_id": profile["id"]}
    first = await owner.post("/runs", body, headers=headers)
    second = await owner.post("/runs", body, headers=headers)
    assert first["id"] == second["id"]
    assert (await owner.get("/runs"))["total"] == 1


async def test_cancel_while_queued_and_after_finish(owner: Api) -> None:
    profile = await _setup(owner)
    run = await owner.post("/runs", {"profile_id": profile["id"]})
    assert (await owner.post(f"/runs/{run['id']}/cancel"))["status"] == "cancelled"
    await work()
    run = await owner.get(f"/runs/{run['id']}")
    assert run["status"] == "cancelled" and run["completed_cases"] == 0
    await owner.post(f"/runs/{run['id']}/cancel", expect=409)
    await owner.delete(f"/runs/{run['id']}")
    await owner.get(f"/runs/{run['id']}", 404)


async def test_cancel_while_running_keeps_finished_cases(owner: Api, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(engine_module, "MONITOR_INTERVAL", 0.05)
    cases = [{"input": f"{n}", "criteria": {"must_include": ["x"]}} for n in range(40)]
    profile = await _setup(owner, cases, execution={"concurrency": 1})
    run = await owner.post("/runs", {"profile_id": profile["id"]})
    worker = asyncio.create_task(work())
    while (await owner.get(f"/runs/{run['id']}"))["completed_cases"] < 2:
        await asyncio.sleep(0.05)
    await owner.delete(f"/runs/{run['id']}", 409)
    await owner.post(f"/runs/{run['id']}/cancel")
    await worker
    run = await owner.get(f"/runs/{run['id']}")
    assert run["status"] == "cancelled"
    assert 2 <= run["completed_cases"] < 40
    assert (await owner.get(f"/runs/{run['id']}/results"))["total"] == run["completed_cases"]


async def test_retry_then_success_and_partial_errors(owner: Api, monkeypatch: pytest.MonkeyPatch) -> None:
    original, attempts = ReferenceTarget.run, []

    async def flaky(self: ReferenceTarget, case: Any, *, attempt_key: str) -> Any:
        attempts.append((case.name, attempt_key))
        if case.name == "good" and len([name for name, _ in attempts if name == "good"]) < 3:
            raise ProviderError("server", "503")
        if case.name == "bad":
            raise ProviderError("bad_request", "no such model")
        return await original(self, case, attempt_key=attempt_key)

    monkeypatch.setattr(ReferenceTarget, "run", flaky)
    run = await owner.run(await _setup(owner, execution={"max_retries": 2}))
    assert run["status"] == "completed" and run["strip"] == "pes"
    rows = {r["case_name"]: r for r in (await owner.get(f"/runs/{run['id']}/results"))["items"]}
    assert rows["good"]["retries"] == 2
    # A request the provider rejected is not repeated.
    assert rows["bad"]["retries"] == 0 and rows["bad"]["failure_category"] == "provider_error"
    # Every attempt of a case carries the same key, so a receiver can drop repeats.
    assert len({key for name, key in attempts if name == "good"}) == 1


async def test_timeout(owner: Api, monkeypatch: pytest.MonkeyPatch) -> None:
    async def slow(*_: Any, **__: Any) -> Any:
        await asyncio.sleep(30)

    monkeypatch.setattr(ReferenceTarget, "run", slow)
    run = await owner.run(await _setup(owner, CASES[:1], execution={"timeout_seconds": 1, "max_retries": 0}))
    row = (await owner.get(f"/runs/{run['id']}/results"))["items"][0]
    assert row["status"] == "error" and row["error_type"] == "timeout" and row["failure_category"] == "timeout"


async def test_rejected_credentials_stop_the_run(owner: Api, monkeypatch: pytest.MonkeyPatch) -> None:
    async def denied(*_: Any, **__: Any) -> Any:
        raise ProviderError("auth", "bad key")

    monkeypatch.setattr(ReferenceTarget, "run", denied)
    run = await owner.run(await _setup(owner))
    assert run["status"] == "failed" and "credentials" in run["error"]


async def test_interrupted_run_resumes_without_repeating_cases(owner: Api, monkeypatch: pytest.MonkeyPatch) -> None:
    """The worker dies after one case. The sweeper re-queues the run and the rest is completed."""
    profile = await _setup(owner, execution={"concurrency": 1})
    run = await owner.post("/runs", {"profile_id": profile["id"]})
    run_id = uuid.UUID(run["id"])
    original, calls = ReferenceTarget.run, []

    async def dies_on_second(self: ReferenceTarget, case: Any, *, attempt_key: str) -> Any:
        calls.append(case.name)
        if len(calls) == 2:
            task.cancel()
            await asyncio.sleep(10)
        return await original(self, case, attempt_key=attempt_key)

    monkeypatch.setattr(ReferenceTarget, "run", dies_on_second)
    task = asyncio.create_task(EvaluationEngine(session_factory()).execute(run_id))
    await asyncio.wait([task])
    assert (await owner.get(f"/runs/{run['id']}"))["status"] == "running"

    # A second worker must not take over while the heartbeat is fresh.
    assert await EvaluationEngine(session_factory()).execute(run_id) is None

    queue = await get_queue()
    await queue.flushdb()
    async with session_factory()() as session:
        stale = datetime.now(UTC) - timedelta(hours=1)
        await session.execute(update(EvaluationRun).where(EvaluationRun.id == run_id).values(heartbeat_at=stale))
        await session.commit()
    await worker_main.recover_runs({"redis": queue})
    await work()
    finished = await owner.get(f"/runs/{run['id']}")
    assert finished["status"] == "completed" and finished["strip"] == "pfs"
    assert calls.count("good") == 1
    async with session_factory()() as session:
        jobs = list(await session.scalars(select(BackgroundJob).where(BackgroundJob.run_id == run_id)))
        results = list(await session.scalars(select(EvaluationResult).where(EvaluationResult.run_id == run_id)))
    assert len(jobs) == 2 and len(results) == 3
    assert sorted(job.status for job in jobs) == ["finished", "lost"]


async def test_concurrent_workers_do_not_double_process(owner: Api) -> None:
    profile = await _setup(owner)
    run = await owner.post("/runs", {"profile_id": profile["id"]})
    results = await asyncio.gather(
        *(EvaluationEngine(session_factory()).execute(uuid.UUID(run["id"])) for _ in range(4))
    )
    assert [r for r in results if r is not None] == ["completed"]
    assert (await owner.get(f"/runs/{run['id']}"))["completed_cases"] == 3


async def test_monthly_quota(owner: Api) -> None:
    profile = await _setup(owner)
    async with session_factory()() as session:
        await session.execute(
            update(Organization).where(Organization.id == uuid.UUID(owner.org_id)).values(monthly_case_quota=4)
        )
        await session.commit()
    await owner.post("/runs", {"profile_id": profile["id"]})
    error = await owner.post("/runs", {"profile_id": profile["id"]}, 402)
    assert "1 left" in error["error"]["message"]


async def test_profiles_that_cannot_run_are_rejected(owner: Api) -> None:
    project, dataset = await owner.project(), await owner.dataset(CASES)
    base = {"name": "p", "project_id": project["id"], "dataset_id": dataset["id"]}
    for settings in (
        {"metrics": []},
        {"metrics": [{"key": "nope"}]},
        {"metrics": [{"key": "latency"}]},
        {"metrics": [{"key": "exact_match", "method": "model"}]},
        {"metrics": [{"key": "ragas.faithfulness"}]},
        {"metrics": [{"key": "exact_match"}, {"key": "exact_match"}]},
        {"metrics": [{"key": "exact_match"}], "gates": [{"metric": "faithfulness", "operator": ">=", "value": 1}]},
        {"metrics": [{"key": "exact_match"}], "execution": {"concurrency": 1000}},
    ):
        await owner.post("/profiles", {**base, "settings": settings}, 422)
    empty = await owner.dataset([], name="Empty")
    profile = await owner.profile(project, empty, ["exact_match"])
    assert "no test cases" in (await owner.post("/runs", {"profile_id": profile["id"]}, 422))["error"]["message"]


async def test_exports(owner: Api) -> None:
    run = await owner.run(await _setup(owner, gates=[{"metric": "score", "operator": ">=", "value": 0.4}]))
    report = await owner.get(f"/runs/{run['id']}/export")
    assert report["totals"]["cases"] == 3 and len(report["results"]) == 3
    assert report["results"][0]["metrics"][0]["key"] == "instruction_adherence"

    rows = list(csv.DictReader(io.StringIO(await owner.get(f"/runs/{run['id']}/export", params={"format": "csv"}))))
    assert [r["status"] for r in rows] == ["passed", "failed", "skipped"]
    # Cells that a spreadsheet would run as a formula are escaped.
    assert rows[2]["input"] == "'=cmd()" and rows[2]["name"] == "'=2+5"

    root = ElementTree.fromstring(await owner.get(f"/runs/{run['id']}/export", params={"format": "junit"}))
    suites = {suite.get("name"): suite for suite in root}
    assert suites["release gates"].get("failures") == "0" and suites["Gate"].get("failures") == "1"


async def test_ci_flow(owner: Api) -> None:
    profile = await _setup(owner, name="Release gate", gates=[{"metric": "pass_rate", "operator": ">=", "value": 0.9}])
    ci = await owner.with_key("read", "evaluate")
    source = {"repository": "acme/app", "commit_sha": "a" * 40, "pull_request": 7}
    body = {"profile": "Release gate", "source": source}
    headers = {"Idempotency-Key": "build-1"}
    started = await ci.post("/ci/evaluations", body, 202, headers=headers)
    assert started["finished"] is False and started["passed"] is None
    assert (await ci.post("/ci/evaluations", body, headers=headers))["id"] == started["id"]
    await work()
    done = await ci.get(f"/ci/evaluations/{started['id']}")
    assert done["finished"] is True and done["passed"] is False
    assert done["message"] == "Failed gates: Pass rate."
    run = await owner.get(f"/runs/{started['id']}")
    assert run["trigger"] == "ci" and run["source"]["pull_request"] == 7
    by_id = await ci.post("/ci/evaluations", {"profile": profile["id"]})
    assert by_id["id"] != started["id"]
    await ci.post("/ci/evaluations", {"profile": "Missing"}, 422)
    await ci.post("/ci/evaluations", {"profile": "Release gate", "source": {"build_url": "javascript:alert(1)"}}, 422)


async def test_ci_without_gates_requires_every_case_to_pass(owner: Api) -> None:
    await _setup(owner, name="No gates")
    ci = await owner.with_key("read", "evaluate")
    started = await ci.post("/ci/evaluations", {"profile": "No gates"})
    await work()
    assert (await ci.get(f"/ci/evaluations/{started['id']}"))["passed"] is False


async def test_dashboard_matches_the_stored_runs(owner: Api) -> None:
    run = await owner.run(await _setup(owner))
    dashboard = await owner.get("/dashboard")
    totals = dashboard["totals"]
    assert (totals["runs"], totals["passed_cases"], totals["failed_cases"]) == (1, 1, 1)
    assert totals["average_score"] == run["score"] and totals["cost_usd"] == pytest.approx(run["cost_usd"])
    assert totals["tokens"] == run["input_tokens"] + run["output_tokens"]
    assert len(dashboard["daily"]) == 30 and dashboard["daily"][-1]["runs"] == 1 and dashboard["daily"][0]["runs"] == 0
    assert dashboard["recent_failures"][0]["case_name"] == "bad"
    analytics = await owner.get("/analytics", params={"model": "reference-small", "days": 7})
    assert analytics["by_model"][0]["cases"] == 3
    assert (await owner.get("/analytics", params={"model": "other"}))["totals"]["runs"] == 0


async def test_system_status(owner: Api) -> None:
    await worker_main.heartbeat({"redis": await get_queue()})
    status = await owner.get("/system/status")
    assert status["worker"]["status"] == "healthy" and status["worker"]["queue_depth"] >= 0
