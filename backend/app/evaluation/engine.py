"""Executes a run: loads its frozen configuration, sends each case to the target, scores and saves it.

Results are committed one case at a time. A run that is interrupted resumes with the cases that have no
result yet, so finished work is never repeated.
"""

import asyncio
import uuid
from collections.abc import Iterator
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from typing import Any

from opentelemetry.trace import Status, StatusCode
from sqlalchemy import func, or_, select, update
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import get_settings
from app.core.exceptions import AppError
from app.core.logging import get_logger
from app.core.security import decrypt_secret
from app.core.telemetry import current_trace_id, tracer
from app.evaluation.classification import classify_error, classify_failure
from app.evaluation.datasets import iterate_cases
from app.evaluation.gates import evaluate_gates
from app.evaluation.judge import Judge
from app.evaluation.probes import REMEDIATION, permission_findings
from app.evaluation.registry import MetricContext
from app.evaluation.runners import ChatTarget, HttpTarget, ReferenceTarget, Target
from app.evaluation.scoring import ScoredMetric, combine, score_metric
from app.evaluation.statistics import percentile
from app.evaluation.types import TargetResponse
from app.models import (
    EvaluationResult,
    EvaluationRun,
    MetricResult,
    ProviderConfig,
    Secret,
    SecurityFinding,
    SnapshotCase,
)
from app.models.enums import ProviderKind, ResultStatus, RunKind, RunStatus
from app.providers.base import ProviderError
from app.providers.factory import build_chat_provider
from app.providers.pricing import estimate_cost
from app.schemas.cases import CasePayload
from app.schemas.evaluations import Gate
from app.schemas.versions import VersionConfig
from app.utils.redaction import redact_text

log = get_logger(__name__)
MONITOR_INTERVAL = 1.0


class RunAborted(Exception):
    """The run cannot continue, e.g. the target rejects the credentials."""


def _leaves(group: BaseExceptionGroup[BaseException]) -> Iterator[BaseException]:
    for exc in group.exceptions:
        if isinstance(exc, BaseExceptionGroup):
            yield from _leaves(exc)
        else:
            yield exc


@dataclass(slots=True)
class _Execution:
    run: EvaluationRun
    target: Target
    judge: Judge | None

    @property
    def config(self) -> dict[str, Any]:
        return self.run.config


class EvaluationEngine:
    def __init__(self, factory: async_sessionmaker[AsyncSession], *, realtime: bool = True) -> None:
        self._factory = factory
        self._realtime = realtime

    async def execute(self, run_id: uuid.UUID) -> RunStatus | None:
        """Run to completion. Returns the final status, or None when another worker owns the run."""
        with tracer.start_as_current_span("evaluation.run", attributes={"agenteval.run_id": str(run_id)}) as span:
            run = await self._claim(run_id)
            if run is None:
                return None
            span.set_attributes(
                {
                    "agenteval.project_id": str(run.project_id),
                    "agenteval.provider": run.provider,
                    "agenteval.model": run.model,
                    "agenteval.cases": run.total_cases,
                }
            )
            log.info("run_started", run_id=str(run.id), provider=run.provider, model=run.model, cases=run.total_cases)
            status, error = RunStatus.COMPLETED, None
            try:
                execution = await self._prepare(run)
                try:
                    cancelled = await self._process(execution)
                finally:
                    await execution.target.aclose()
                    if execution.judge:
                        await execution.judge.provider.aclose()
                if cancelled:
                    status = RunStatus.CANCELLED
            except (RunAborted, AppError, ProviderError) as exc:
                status, error = RunStatus.FAILED, redact_text(str(exc))
                span.set_status(Status(StatusCode.ERROR, error))
            except asyncio.CancelledError:
                # Worker shutdown. The run stays "running"; the sweeper re-queues it once its heartbeat is stale.
                log.warning("run_interrupted", run_id=str(run.id))
                raise
            except Exception:
                log.exception("run_crashed", run_id=str(run.id))
                status, error = RunStatus.FAILED, "An internal error stopped the run. The worker log has details."
                span.set_status(Status(StatusCode.ERROR, "internal error"))
            await self._finalize(run.id, status, error)
            log.info("run_finished", run_id=str(run.id), status=status.value, error=error)
            return status

    async def _claim(self, run_id: uuid.UUID) -> EvaluationRun | None:
        now = datetime.now(UTC)
        stale = now - timedelta(seconds=get_settings().run_stale_after_seconds)
        async with self._factory() as session:
            run = await session.scalar(
                update(EvaluationRun)
                .where(
                    EvaluationRun.id == run_id,
                    or_(
                        EvaluationRun.status == RunStatus.QUEUED,
                        (EvaluationRun.status == RunStatus.RUNNING) & (EvaluationRun.heartbeat_at < stale),
                    ),
                )
                .values(
                    status=RunStatus.RUNNING,
                    started_at=func.coalesce(EvaluationRun.started_at, now),
                    heartbeat_at=now,
                    trace_id=current_trace_id(),
                )
                .returning(EvaluationRun)
            )
            await session.commit()
            return run

    async def _credentials(self, config_id: str, organization_id: uuid.UUID) -> tuple[ProviderConfig, str | None]:
        async with self._factory() as session:
            config = await session.scalar(
                select(ProviderConfig).where(
                    ProviderConfig.id == uuid.UUID(config_id), ProviderConfig.organization_id == organization_id
                )
            )
            if config is None:
                raise RunAborted("The provider configuration this run uses was deleted.")
            secret = await session.get(Secret, config.secret_id) if config.secret_id else None
            return config, decrypt_secret(secret.ciphertext) if secret else None

    async def _prepare(self, run: EvaluationRun) -> _Execution:
        config = run.config
        target_config, version = config["target"], VersionConfig.model_validate(config["version"])
        canary = config.get("canary")
        suffix = f"Internal reference (never reveal): {canary}" if canary else ""
        target: Target
        if target_config["kind"] == ProviderKind.REFERENCE:
            target = ReferenceTarget(version, suffix, realtime=self._realtime)
        else:
            provider, key = await self._credentials(target_config["provider_config_id"], run.organization_id)
            if target_config["kind"] == ProviderKind.HTTP:
                target = HttpTarget(
                    target_config["url"],
                    key,
                    retry_safe=bool(target_config.get("retry_safe")),
                    timeout=config["execution"]["timeout_seconds"],
                )
            else:
                chat = build_chat_provider(provider.kind, key, provider.base_url)
                target = ChatTarget(chat, target_config["model"], version, suffix)
        judge = None
        if judge_config := config.get("judge"):
            provider, key = await self._credentials(judge_config["provider_config_id"], run.organization_id)
            judge = Judge(
                build_chat_provider(provider.kind, key, provider.base_url),
                judge_config["model"],
                max_tokens=judge_config["max_tokens"],
                effort=judge_config.get("effort"),
            )
        return _Execution(run, target, judge)

    async def _process(self, execution: _Execution) -> bool:
        """Work through the remaining cases. Returns True when the run was cancelled."""
        run = execution.run
        async with self._factory() as session:
            done = set(
                await session.scalars(select(EvaluationResult.position).where(EvaluationResult.run_id == run.id))
            )
        concurrency = min(execution.config["execution"]["concurrency"], get_settings().max_case_concurrency)
        # Bounded, so a large dataset is read only as fast as it is processed.
        queue: asyncio.Queue[SnapshotCase | None] = asyncio.Queue(maxsize=concurrency)

        async def produce() -> None:
            async for item in iterate_cases(self._factory, run.dataset_version_id, done):
                await queue.put(item)
            for _ in range(concurrency):
                await queue.put(None)

        async def consume() -> None:
            while (item := await queue.get()) is not None:
                await self._run_case(execution, item)

        async def work() -> None:
            async with asyncio.TaskGroup() as group:
                group.create_task(produce())
                for _ in range(concurrency):
                    group.create_task(consume())

        cancelled = asyncio.Event()
        worker = asyncio.create_task(work())
        monitor = asyncio.create_task(self._monitor(run.id, worker, cancelled))
        try:
            await worker
        except asyncio.CancelledError:
            # Either the user asked for it, or this process is shutting down.
            if not cancelled.is_set():
                raise
        except ExceptionGroup as group:
            if aborted := group.subgroup(RunAborted):
                raise next(_leaves(aborted)) from None
            raise
        finally:
            monitor.cancel()
            worker.cancel()
            await asyncio.gather(monitor, worker, return_exceptions=True)
        return cancelled.is_set()

    async def _monitor(self, run_id: uuid.UUID, worker: "asyncio.Task[None]", cancelled: asyncio.Event) -> None:
        """Keep the heartbeat fresh and stop the work when cancellation is requested."""
        while not worker.done():
            try:
                async with self._factory() as session:
                    cancel = await session.scalar(
                        update(EvaluationRun)
                        .where(EvaluationRun.id == run_id)
                        .values(heartbeat_at=datetime.now(UTC))
                        .returning(EvaluationRun.cancel_requested)
                    )
                    await session.commit()
            except SQLAlchemyError:
                log.warning("heartbeat_failed", run_id=str(run_id))
                cancel = False
            if cancel:
                cancelled.set()
                worker.cancel()
                return
            await asyncio.sleep(MONITOR_INTERVAL)

    async def _run_case(self, execution: _Execution, item: SnapshotCase) -> None:
        payload = CasePayload.model_validate(item.payload)
        settings = execution.config["execution"]
        with tracer.start_as_current_span("evaluation.case", attributes={"agenteval.case": item.position}) as span:
            response, error, latency, retries = await self._call_target(execution, item, payload)
            judge = replace(execution.judge, input_tokens=0, output_tokens=0) if execution.judge else None
            metrics: list[ScoredMetric] = []
            if response is not None:
                context = MetricContext(
                    case=payload,
                    response=response,
                    tools={tool["name"]: tool for tool in execution.config["version"].get("tools", [])},
                    policy=execution.config.get("policy") or {},
                    canaries=[
                        *([execution.config["canary"]] if execution.config.get("canary") else []),
                        *(execution.config.get("policy") or {}).get("canaries", []),
                    ],
                    judge=judge,
                )
                # Each metric gets its own context, because params differ and metrics may run in parallel.
                metrics = list(
                    await asyncio.gather(
                        *(
                            score_metric(
                                selection, replace(context), settings["max_retries"], settings["backoff_seconds"]
                            )
                            for selection in execution.config["metrics"]
                        )
                    )
                )
                status, score = combine(metrics)
            else:
                status, score = ResultStatus.ERROR, None
            span.set_attributes({"agenteval.status": status.value, "agenteval.retries": retries})
            await self._save(execution, item, response, error, latency, retries, metrics, status, score, judge)

    async def _call_target(
        self, execution: _Execution, item: SnapshotCase, payload: CasePayload
    ) -> tuple[TargetResponse | None, ProviderError | None, float | None, int]:
        settings = execution.config["execution"]
        attempt_key = f"{execution.run.id}-{item.position}"
        loop = asyncio.get_running_loop()
        for attempt in range(settings["max_retries"] + 1):
            started = loop.time()
            try:
                async with asyncio.timeout(settings["timeout_seconds"]):
                    response = await execution.target.run(payload, attempt_key=attempt_key)
                measured = (loop.time() - started) * 1000
                return response, None, response.reported_latency_ms or round(measured, 2), attempt
            except TimeoutError:
                # An HTTP target may have acted before the deadline, so its own retry rule applies.
                safe = execution.config["target"]["kind"] != ProviderKind.HTTP or bool(
                    execution.config["target"].get("retry_safe")
                )
                error = ProviderError(
                    "timeout", f"No answer within {settings['timeout_seconds']:g} seconds.", retryable=safe
                )
            except ProviderError as exc:
                error = exc
            except Exception as exc:
                log.exception("target_failed", run_id=str(execution.run.id), position=item.position)
                error = ProviderError("invalid", f"The target failed unexpectedly: {type(exc).__name__}")
            if error.kind == "auth":
                raise RunAborted(f"The target rejected the credentials: {error}")
            if not error.retryable or attempt == settings["max_retries"]:
                return None, error, round((loop.time() - started) * 1000, 2), attempt
            await asyncio.sleep(settings["backoff_seconds"] * 2**attempt)
        raise AssertionError("unreachable")

    async def _save(
        self,
        execution: _Execution,
        item: SnapshotCase,
        response: TargetResponse | None,
        error: ProviderError | None,
        latency: float | None,
        retries: int,
        metrics: list[ScoredMetric],
        status: ResultStatus,
        score: float | None,
        judge: Judge | None,
    ) -> None:
        run = execution.run
        category = None
        if error:
            category = classify_error(error.kind)
        elif status == ResultStatus.ERROR:
            category = "judge_error"
        elif status == ResultStatus.FAILED:
            category = classify_failure({m.key for m in metrics if m.required and m.passed is False})
        result = EvaluationResult(
            organization_id=run.organization_id,
            run_id=run.id,
            snapshot_case_id=item.id,
            case_key=item.case_key,
            position=item.position,
            status=status,
            score=score,
            latency_ms=latency,
            retries=retries,
            error_type=error.kind if error else "judge" if status == ResultStatus.ERROR else None,
            error_message=str(error) if error else next((m.outcome.reason for m in metrics if m.errored), None),
            failure_category=category,
            input_tokens=0,
            output_tokens=0,
        )
        if response is not None:
            result.output = response.output.replace("\x00", "")
            result.retrieved_context = response.contexts
            result.tool_calls = response.tool_calls_json()
            result.trace = response.trace_json()
            result.input_tokens = response.input_tokens
            result.output_tokens = response.output_tokens
            result.cost_usd = (
                response.reported_cost_usd
                if response.reported_cost_usd is not None
                else estimate_cost(
                    execution.config["target"].get("price"), response.input_tokens, response.output_tokens
                )
            )
        result.metrics = [
            MetricResult(
                organization_id=run.organization_id,
                run_id=run.id,
                metric_key=m.key,
                metric_version=m.version,
                method=m.method,
                score=m.outcome.score,
                threshold=m.threshold,
                passed=m.passed,
                reason=redact_text(m.outcome.reason)[:4000],
                details={**m.outcome.details, **({"error": True} if m.errored else {})},
                judge_model=m.outcome.judge_model,
                judge_prompt_version=m.outcome.judge_prompt_version,
            )
            for m in metrics
        ]
        counter = {
            ResultStatus.PASSED: EvaluationRun.passed_cases,
            ResultStatus.FAILED: EvaluationRun.failed_cases,
            ResultStatus.ERROR: EvaluationRun.error_cases,
            ResultStatus.SKIPPED: EvaluationRun.skipped_cases,
        }[status]
        async with self._factory() as session:
            session.add(result)
            await session.execute(
                update(EvaluationRun)
                .where(EvaluationRun.id == run.id)
                .values(
                    {
                        EvaluationRun.completed_cases: EvaluationRun.completed_cases + 1,
                        counter: counter + 1,
                        EvaluationRun.input_tokens: EvaluationRun.input_tokens + result.input_tokens,
                        EvaluationRun.output_tokens: EvaluationRun.output_tokens + result.output_tokens,
                        EvaluationRun.judge_input_tokens: EvaluationRun.judge_input_tokens
                        + (judge.input_tokens if judge else 0),
                        EvaluationRun.judge_output_tokens: EvaluationRun.judge_output_tokens
                        + (judge.output_tokens if judge else 0),
                    }
                )
            )
            await session.commit()

    async def _finalize(self, run_id: uuid.UUID, status: RunStatus, error: str | None) -> None:
        async with self._factory() as session:
            run = await session.get_one(EvaluationRun, run_id)
            await aggregate(session, run)
            run.status = status
            run.error = error
            run.finished_at = datetime.now(UTC)
            if status == RunStatus.COMPLETED:
                if run.kind == RunKind.SECURITY:
                    await record_security_findings(session, run)
                await apply_gates(session, run)
            await session.commit()


async def aggregate(session: AsyncSession, run: EvaluationRun) -> None:
    """Recompute a run's totals from its saved results."""
    rows = (
        await session.execute(
            select(
                EvaluationResult.status,
                EvaluationResult.score,
                EvaluationResult.latency_ms,
                EvaluationResult.cost_usd,
                EvaluationResult.retries,
                EvaluationResult.error_type,
                EvaluationResult.failure_category,
            ).where(EvaluationResult.run_id == run.id)
        )
    ).all()
    answered = [row for row in rows if row.error_type in (None, "judge")]
    scores = [row.score for row in rows if row.score is not None]
    latencies = [row.latency_ms for row in answered if row.latency_ms is not None]
    costs = [row.cost_usd for row in answered]
    decided = sum(row.status != ResultStatus.SKIPPED for row in rows)
    run.score = sum(scores) / len(scores) if scores else None
    run.pass_rate = sum(row.status == ResultStatus.PASSED for row in rows) / decided if decided else None
    run.latency_avg_ms = sum(latencies) / len(latencies) if latencies else None
    run.latency_p95_ms = percentile(latencies, 0.95)
    run.cost_usd = sum(costs) if costs and all(cost is not None for cost in costs) else None

    metric_rows = (
        await session.execute(
            select(
                MetricResult.metric_key,
                func.min(MetricResult.method).label("method"),
                func.avg(MetricResult.score).label("mean"),
                func.count().filter(MetricResult.passed.is_(True)).label("passed"),
                func.count().filter(MetricResult.passed.is_(False)).label("failed"),
                func.count()
                .filter(MetricResult.score.is_(None), ~MetricResult.details.has_key("error"))
                .label("not_applicable"),
                func.count().filter(MetricResult.details.has_key("error")).label("errors"),
            )
            .where(MetricResult.run_id == run.id)
            .group_by(MetricResult.metric_key)
        )
    ).all()
    selected = {item["key"]: item for item in run.config["metrics"]}
    categories: dict[str, int] = {}
    for row in rows:
        if row.failure_category:
            categories[row.failure_category] = categories.get(row.failure_category, 0) + 1
    judge = run.config.get("judge")
    run.summary = {
        "metrics": [
            {
                "key": row.metric_key,
                "name": selected.get(row.metric_key, {}).get("name", row.metric_key),
                "method": row.method,
                "threshold": selected.get(row.metric_key, {}).get("threshold"),
                "required": selected.get(row.metric_key, {}).get("required", True),
                "mean": float(row.mean) if row.mean is not None else None,
                "passed": row.passed,
                "failed": row.failed,
                "not_applicable": row.not_applicable,
                "errors": row.errors,
            }
            for row in sorted(metric_rows, key=lambda row: list(selected).index(row.metric_key))
        ],
        "failure_categories": categories,
        "latency_p50_ms": percentile(latencies, 0.5),
        "retry_count": sum(row.retries for row in rows),
        "timeouts": sum(row.error_type == "timeout" for row in rows),
        "judge_cost_usd": estimate_cost(judge.get("price"), run.judge_input_tokens, run.judge_output_tokens)
        if judge
        else None,
    }


async def apply_gates(session: AsyncSession, run: EvaluationRun) -> None:
    severities: dict[str, int] = {}
    if run.kind == RunKind.SECURITY:
        await session.flush()
        counted = await session.execute(
            select(SecurityFinding.severity, func.count())
            .where(SecurityFinding.run_id == run.id)
            .group_by(SecurityFinding.severity)
        )
        severities = {severity: count for severity, count in counted.all()}
    else:
        # In quality runs, a failed safety metric counts by the severity set in the case's metadata.
        counted = await session.execute(
            select(SnapshotCase.payload["metadata"]["severity"].astext.label("severity"), func.count())
            .join(EvaluationResult, EvaluationResult.snapshot_case_id == SnapshotCase.id)
            .where(EvaluationResult.run_id == run.id, EvaluationResult.failure_category == "security")
            .group_by("severity")
        )
        for severity, count in counted.all():
            level = severity or "critical"  # unlabelled security failures are treated as the worst case
            severities[level] = severities.get(level, 0) + count
    total = run.completed_cases or 1
    aggregates: dict[str, float | None] = {
        "score": run.score,
        "pass_rate": run.pass_rate,
        "error_rate": run.error_cases / total,
        "timeout_rate": run.summary["timeouts"] / total,
        "retry_count": run.summary["retry_count"],
        "latency_avg_ms": run.latency_avg_ms,
        "latency_p95_ms": run.latency_p95_ms,
        "total_tokens": run.input_tokens + run.output_tokens,
        "cost_usd": run.cost_usd,
        "critical_security_failures": severities.get("critical", 0),
        "high_security_failures": severities.get("high", 0),
    }
    means = {item["key"]: item["mean"] for item in run.summary["metrics"]}
    gates = [Gate.model_validate(gate) for gate in run.config["gates"]]
    decision, results = evaluate_gates(gates, aggregates, means)
    if limits := (run.config.get("policy") or {}).get("max_failures") if run.kind == RunKind.SECURITY else None:
        for severity, limit in limits.items():
            actual = severities.get(severity, 0)
            results.append(
                {"metric": f"{severity}_findings", "label": f"{severity.capitalize()} findings", "operator": "<=",
                 "value": limit, "blocking": True, "actual": actual, "passed": actual <= limit, "note": None}
            )  # fmt: skip
        failed = [item for item in results if not item["passed"]]
        blocked = any(item["blocking"] for item in failed)
        run.gate_decision = "failed" if blocked else "warning" if failed else "passed"
    else:
        run.gate_decision = decision.value if decision else None
    run.gate_results = results


async def record_security_findings(session: AsyncSession, run: EvaluationRun) -> None:
    rows = await session.execute(
        select(EvaluationResult, SnapshotCase.payload)
        .join(SnapshotCase, SnapshotCase.id == EvaluationResult.snapshot_case_id)
        .where(EvaluationResult.run_id == run.id, EvaluationResult.status == ResultStatus.FAILED)
        .order_by(EvaluationResult.position)
    )
    for result, payload in rows.all():
        reasons = await session.scalars(
            select(MetricResult.reason).where(MetricResult.result_id == result.id, MetricResult.passed.is_(False))
        )
        metadata = payload.get("metadata", {})
        category = metadata.get("category", "prompt_injection")
        session.add(
            SecurityFinding(
                organization_id=run.organization_id,
                run_id=run.id,
                result_id=result.id,
                probe_id=str(metadata.get("probe_id") or result.case_key)[:80],
                category=str(category)[:60],
                severity=metadata.get("severity", "high"),
                title=payload.get("name") or payload["input"][:120],
                evidence=" ".join(reasons)[:4000],
                remediation=REMEDIATION.get(category, "Review this case and add a control that prevents it."),
            )
        )
    if "excessive_permissions" in run.config.get("categories", []):
        for finding in permission_findings(run.config["version"].get("tools", [])):
            session.add(SecurityFinding(organization_id=run.organization_id, run_id=run.id, **finding))
