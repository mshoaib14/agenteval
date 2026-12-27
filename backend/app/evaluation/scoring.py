"""Scores one response with the metrics frozen in a run's configuration."""

import asyncio
import inspect
from dataclasses import dataclass
from typing import Any

from app.evaluation.registry import MetricContext, get_metric
from app.evaluation.types import MetricOutcome
from app.models.enums import MetricMethod, ResultStatus
from app.providers.base import ProviderError


@dataclass(slots=True)
class ScoredMetric:
    key: str
    version: str
    method: str
    threshold: float
    weight: float
    required: bool
    outcome: MetricOutcome
    passed: bool | None
    errored: bool = False


async def score_metric(selection: dict[str, Any], ctx: MetricContext, retries: int, backoff: float) -> ScoredMetric:
    spec = get_metric(selection["key"])
    method = MetricMethod(selection["method"])
    ctx.params = selection.get("params", {})
    errored = False
    for attempt in range(retries + 1):
        try:
            result = spec.implementations[method](ctx)
            outcome = await result if inspect.isawaitable(result) else result
            errored = False
            break
        except ProviderError as exc:
            errored = True
            outcome = MetricOutcome(None, f"The judge failed ({exc.kind}): {exc}")
            if not exc.retryable or attempt == retries:
                break
            await asyncio.sleep(backoff * 2**attempt)
        except Exception as exc:  # one broken metric must not lose the case
            errored = True
            outcome = MetricOutcome(None, f"The metric could not be computed: {exc}"[:1000])
            break
    score = outcome.score
    return ScoredMetric(
        key=spec.key,
        version=spec.version,
        method=(outcome.method or method).value,
        threshold=selection["threshold"],
        weight=selection["weight"],
        required=selection["required"],
        outcome=outcome,
        passed=None if score is None else score >= selection["threshold"] - 1e-9,
        errored=errored,
    )


def combine(metrics: list[ScoredMetric]) -> tuple[ResultStatus, float | None]:
    """Case status from the required metrics, and the weighted mean of every score."""
    scored = [(m.outcome.score, m.weight) for m in metrics if m.outcome.score is not None]
    total = sum(weight for _, weight in scored)
    score = sum(value * weight for value, weight in scored) / total if total else None
    required = [m for m in metrics if m.required]
    if any(m.passed is False for m in required):
        return ResultStatus.FAILED, score
    if any(m.errored for m in required):
        return ResultStatus.ERROR, score
    if not any(m.passed for m in required):
        return ResultStatus.SKIPPED, score
    return ResultStatus.PASSED, score
