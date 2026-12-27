"""Compares a candidate run with a baseline and decides whether it is safe to release."""

import uuid
from dataclasses import dataclass, field
from typing import Any

from pydantic import Field

from app.evaluation.registry import all_metrics
from app.evaluation.statistics import mcnemar_exact, mean, paired_summary
from app.models.enums import Decision
from app.schemas.common import Schema


class RegressionThresholds(Schema):
    """Project-level tolerances. `max_*_drop` are absolute points on the 0-1 scale."""

    max_score_drop: float = Field(default=0.03, ge=0, le=1)
    max_metric_drop: float = Field(default=0.05, ge=0, le=1)
    max_new_failures: int = Field(default=0, ge=0)
    max_latency_increase: float = Field(default=0.25, ge=0, description="Relative, 0.25 = 25%")
    max_cost_increase: float = Field(default=0.25, ge=0, description="Relative, 0.25 = 25%")
    # A change smaller than this many milliseconds is never a latency finding.
    latency_noise_floor_ms: float = Field(default=50, ge=0)
    block_on_security: bool = True


@dataclass(slots=True)
class CaseOutcome:
    result_id: uuid.UUID
    case_key: str
    name: str
    status: str
    score: float | None
    latency_ms: float | None
    metrics: dict[str, tuple[float | None, bool | None, str]]  # key -> score, passed, method


@dataclass(slots=True)
class RunFacts:
    score: float | None
    pass_rate: float | None
    cost_usd: float | None
    latency_avg_ms: float | None
    latency_p95_ms: float | None
    metric_means: dict[str, float | None]
    cases: dict[str, CaseOutcome]


@dataclass(slots=True)
class Finding:
    type: str
    level: Decision  # FAILED blocks the release, WARNING does not
    message: str
    metric_key: str | None = None
    case: CaseOutcome | None = None
    baseline_case: CaseOutcome | None = None
    baseline_value: float | None = None
    candidate_value: float | None = None


@dataclass(slots=True)
class ComparisonReport:
    decision: Decision
    explanation: str
    summary: dict[str, Any]
    findings: list[Finding] = field(default_factory=list)


def _metric_name(key: str) -> str:
    spec = all_metrics().get(key)
    return spec.name if spec else key


def _is_safety(key: str) -> bool:
    spec = all_metrics().get(key)
    return spec is not None and spec.category == "safety"


def _increase(before: float | None, after: float | None) -> float | None:
    if before is None or after is None or before <= 0:
        return None
    return (after - before) / before


def compare_runs(baseline: RunFacts, candidate: RunFacts, limits: RegressionThresholds) -> ComparisonReport:
    shared = [key for key in baseline.cases if key in candidate.cases]
    findings: list[Finding] = []

    metric_rows = _compare_metrics(baseline, candidate, shared, limits, findings)
    newly_failed, newly_passed = _compare_cases(baseline, candidate, shared, limits, findings)

    if baseline.score is not None and candidate.score is not None:
        drop = baseline.score - candidate.score
        if drop > limits.max_score_drop:
            findings.append(
                Finding(
                    "score_drop",
                    Decision.FAILED,
                    f"Overall score fell from {baseline.score:.3f} to {candidate.score:.3f}, "
                    f"more than the {limits.max_score_drop:.3f} allowed.",
                    baseline_value=baseline.score,
                    candidate_value=candidate.score,
                )
            )
    _compare_operations(baseline, candidate, limits, findings)

    if not shared:
        findings.append(
            Finding(
                "no_shared_cases", Decision.WARNING, "The runs have no cases in common, so cases were not compared."
            )
        )
    elif len(shared) < max(len(baseline.cases), len(candidate.cases)):
        findings.append(
            Finding(
                "dataset_changed",
                Decision.WARNING,
                f"Only {len(shared)} cases appear in both runs. The dataset changed between them.",
            )
        )

    order = {Decision.FAILED: 0, Decision.WARNING: 1, Decision.PASSED: 2}
    findings.sort(key=lambda finding: order[finding.level])
    decision = min((finding.level for finding in findings), key=lambda level: order[level], default=Decision.PASSED)
    score_pairs = [
        (before, after)
        for key in shared
        if (before := baseline.cases[key].score) is not None and (after := candidate.cases[key].score) is not None
    ]
    summary = {
        "shared_cases": len(shared),
        "baseline_cases": len(baseline.cases),
        "candidate_cases": len(candidate.cases),
        "newly_failed": len(newly_failed),
        "newly_passed": len(newly_passed),
        "newly_passed_cases": [
            {"case_key": c.case_key, "name": c.name, "result_id": str(c.result_id)} for c in newly_passed
        ],
        "flip_p_value": mcnemar_exact(len(newly_failed), len(newly_passed)),
        "score": {"baseline": baseline.score, "candidate": candidate.score, **paired_summary(score_pairs)},
        "pass_rate": {"baseline": baseline.pass_rate, "candidate": candidate.pass_rate},
        "latency_avg_ms": {"baseline": baseline.latency_avg_ms, "candidate": candidate.latency_avg_ms},
        "latency_p95_ms": {"baseline": baseline.latency_p95_ms, "candidate": candidate.latency_p95_ms},
        "cost_usd": {"baseline": baseline.cost_usd, "candidate": candidate.cost_usd},
        "metrics": metric_rows,
    }
    return ComparisonReport(decision, _explain(decision, findings, summary), summary, findings)


def _compare_metrics(
    baseline: RunFacts,
    candidate: RunFacts,
    shared: list[str],
    limits: RegressionThresholds,
    findings: list[Finding],
) -> list[dict[str, Any]]:
    rows = []
    for key in sorted(set(baseline.metric_means) | set(candidate.metric_means)):
        before, after = baseline.metric_means.get(key), candidate.metric_means.get(key)
        pairs, methods = [], set()
        for case_key in shared:
            old = baseline.cases[case_key].metrics.get(key)
            new = candidate.cases[case_key].metrics.get(key)
            methods |= {entry[2] for entry in (old, new) if entry}
            if old and new and old[0] is not None and new[0] is not None:
                pairs.append((old[0], new[0]))
        comparable = len(methods) <= 1
        rows.append(
            {"key": key, "name": _metric_name(key), "baseline": before, "candidate": after,
             "comparable": comparable, **paired_summary(pairs)}
        )  # fmt: skip
        if not comparable:
            findings.append(
                Finding(
                    "method_changed",
                    Decision.WARNING,
                    f"{_metric_name(key)} was scored by different methods in the two runs, so its values are not comparable.",
                    metric_key=key,
                )
            )
        elif before is not None and after is not None and before - after > limits.max_metric_drop:
            security = _is_safety(key)
            tool = key.startswith("tool_") or key in {"workflow_completion", "action_adherence"}
            findings.append(
                Finding(
                    "security_regression" if security else "tool_regression" if tool else "metric_drop",
                    Decision.WARNING if security and not limits.block_on_security else Decision.FAILED,
                    f"{_metric_name(key)} fell from {before:.3f} to {after:.3f}.",
                    metric_key=key,
                    baseline_value=before,
                    candidate_value=after,
                )
            )
    return rows


def _compare_cases(
    baseline: RunFacts,
    candidate: RunFacts,
    shared: list[str],
    limits: RegressionThresholds,
    findings: list[Finding],
) -> tuple[list[CaseOutcome], list[CaseOutcome]]:
    newly_failed, newly_passed = [], []
    for key in shared:
        old, new = baseline.cases[key], candidate.cases[key]
        if old.status == "passed" and new.status in ("failed", "error"):
            newly_failed.append(new)
        elif old.status in ("failed", "error") and new.status == "passed":
            newly_passed.append(new)
    over = len(newly_failed) > limits.max_new_failures
    for case in newly_failed:
        old = baseline.cases[case.case_key]
        broke = [
            name for name, (_, passed, _) in case.metrics.items()
            if passed is False and old.metrics.get(name, (None, None, ""))[1] is not False
        ]  # fmt: skip
        security = any(_is_safety(name) for name in broke)
        blocking = over or (security and limits.block_on_security)
        cause = ", ".join(_metric_name(name) for name in broke) or "the target returned an error"
        findings.append(
            Finding(
                "security_regression" if security else "newly_failing_case",
                Decision.FAILED if blocking else Decision.WARNING,
                f"Passed in the baseline, fails now: {cause}.",
                case=case,
                baseline_case=old,
                baseline_value=old.score,
                candidate_value=case.score,
            )
        )
    return newly_failed, newly_passed


def _compare_operations(
    baseline: RunFacts, candidate: RunFacts, limits: RegressionThresholds, findings: list[Finding]
) -> None:
    before, after = baseline.latency_p95_ms, candidate.latency_p95_ms
    rise = _increase(before, after)
    if (
        rise is not None and before is not None and after is not None
        and rise > limits.max_latency_increase and after - before > limits.latency_noise_floor_ms
    ):  # fmt: skip
        findings.append(
            Finding(
                "latency_increase",
                Decision.WARNING,
                f"P95 latency rose {rise:.0%}, from {before:.0f} ms to {after:.0f} ms.",
                baseline_value=before,
                candidate_value=after,
            )
        )
    # Compare cost per case, so datasets of different sizes stay comparable.
    old_cost = baseline.cost_usd / len(baseline.cases) if baseline.cost_usd and baseline.cases else None
    new_cost = candidate.cost_usd / len(candidate.cases) if candidate.cost_usd and candidate.cases else None
    rise = _increase(old_cost, new_cost)
    if rise is not None and rise > limits.max_cost_increase:
        findings.append(
            Finding(
                "cost_increase",
                Decision.WARNING,
                f"Estimated cost per case rose {rise:.0%}.",
                baseline_value=old_cost,
                candidate_value=new_cost,
            )
        )


def _explain(decision: Decision, findings: list[Finding], summary: dict[str, Any]) -> str:
    if decision == Decision.PASSED:
        text = f"No regressions beyond the project's thresholds across {summary['shared_cases']} shared cases."
        if summary["newly_passed"]:
            text += f" {summary['newly_passed']} cases that failed before now pass."
        return text
    deciding = [finding for finding in findings if finding.level == decision]
    parts = [finding.message for finding in deciding if finding.case is None][:3]
    if cases := sum(finding.case is not None for finding in deciding):
        parts.insert(
            0,
            f"{cases} {'case' if cases == 1 else 'cases'} that passed in the baseline now {'fails' if cases == 1 else 'fail'}.",
        )
    lead = "Do not release." if decision == Decision.FAILED else "Review before releasing."
    return " ".join([lead, *parts])


def metric_means(cases: dict[str, CaseOutcome]) -> dict[str, float | None]:
    keys = {key for case in cases.values() for key in case.metrics}
    return {
        key: mean([s for case in cases.values() if key in case.metrics and (s := case.metrics[key][0]) is not None])
        for key in keys
    }
