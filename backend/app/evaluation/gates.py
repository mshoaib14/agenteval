"""Release gates: conditions on a finished run."""

import operator
from collections.abc import Callable
from typing import Any

from app.evaluation.registry import all_metrics
from app.models.enums import Decision
from app.schemas.evaluations import GATE_METRICS, Gate

_COMPARE: dict[str, Callable[[float, float], bool]] = {
    ">=": operator.ge,
    "<=": operator.le,
    "==": operator.eq,
}


def check_gate_metric(key: str) -> None:
    if key not in GATE_METRICS and (key not in all_metrics() or all_metrics()[key].scope == "run"):
        raise ValueError(f"Unknown gate metric: {key}")


def gate_label(key: str) -> str:
    return GATE_METRICS.get(key) or all_metrics()[key].name


def evaluate_gates(
    gates: list[Gate], aggregates: dict[str, float | None], metric_means: dict[str, float | None]
) -> tuple[Decision | None, list[dict[str, Any]]]:
    """A gate with nothing to measure fails: missing evidence is not a pass."""
    results = []
    for gate in gates:
        actual = aggregates[gate.metric] if gate.metric in GATE_METRICS else metric_means.get(gate.metric)
        passed = actual is not None and _COMPARE[gate.operator](round(actual, 6), gate.value)
        results.append(
            {
                **gate.model_dump(),
                "label": gate_label(gate.metric),
                "actual": actual,
                "passed": passed,
                "note": None if actual is not None else "Not measured in this run",
            }
        )
    if not results:
        return None, []
    failed = [item for item in results if not item["passed"]]
    if any(item["blocking"] for item in failed):
        return Decision.FAILED, results
    return (Decision.WARNING if failed else Decision.PASSED), results
