import uuid
from typing import Any

import pytest

from app.evaluation import text
from app.evaluation.classification import FAILURE_CATEGORIES, classify_error, classify_failure
from app.evaluation.gates import evaluate_gates
from app.evaluation.registry import get_metric
from app.evaluation.regression import CaseOutcome, RegressionThresholds, RunFacts, compare_runs, metric_means
from app.evaluation.scoring import combine, score_metric
from app.evaluation.statistics import mcnemar_exact, paired_summary, percentile
from app.models.enums import Decision, ResultStatus
from app.providers.base import ProviderError
from app.providers.pricing import estimate_cost, resolve_price
from app.schemas.evaluations import Gate
from tests.unit.helpers import context


async def _score(
    key: str, output: str, *, threshold: float = 1.0, required: bool = True, weight: float = 1, **case: Any
):
    selection = {"key": key, "method": "deterministic", "threshold": threshold, "weight": weight, "required": required}
    return await score_metric(selection, context(output, case=case), retries=0, backoff=0)


async def test_required_metric_decides_the_status() -> None:
    good = await _score("exact_match", "a", expected_output="a", weight=3)
    bad = await _score("exact_match", "b", expected_output="a")
    optional = await _score("exact_match", "b", expected_output="a", required=False)
    assert combine([good, bad]) == (ResultStatus.FAILED, 0.75)
    assert combine([good, optional]) == (ResultStatus.PASSED, 0.75)


async def test_nothing_measurable_is_skipped_not_passed() -> None:
    unscored = await _score("exact_match", "a")
    assert unscored.passed is None
    assert combine([unscored]) == (ResultStatus.SKIPPED, None)


async def test_a_broken_metric_is_an_error(monkeypatch: pytest.MonkeyPatch) -> None:
    spec = get_metric("exact_match")

    def explode(_: Any) -> Any:
        raise RuntimeError("no")

    monkeypatch.setitem(spec.implementations, spec.methods[0], explode)
    broken = await _score("exact_match", "a", expected_output="a")
    assert combine([broken])[0] == ResultStatus.ERROR


async def test_judge_calls_are_retried(monkeypatch: pytest.MonkeyPatch) -> None:
    spec, attempts = get_metric("exact_match"), []

    def flaky(_: Any) -> Any:
        attempts.append(1)
        raise ProviderError("rate_limit", "slow down")

    monkeypatch.setitem(spec.implementations, spec.methods[0], flaky)
    selection = {"key": "exact_match", "method": "deterministic", "threshold": 1, "weight": 1, "required": True}
    result = await score_metric(selection, context("a"), retries=2, backoff=0)
    assert len(attempts) == 3
    assert result.errored and "rate_limit" in result.outcome.reason


def test_auto_method_prefers_the_judge_and_refuses_without_one() -> None:
    assert get_metric("faithfulness").resolve_method("auto", judge_available=True) == "model"
    assert get_metric("faithfulness").resolve_method("auto", judge_available=False) == "heuristic"
    with pytest.raises(ValueError, match="judge"):
        get_metric("faithfulness").resolve_method("model", judge_available=False)
    with pytest.raises(ValueError, match="no model implementation"):
        get_metric("exact_match").resolve_method("model", judge_available=True)


def test_gates() -> None:
    gates = [
        Gate(metric="score", operator=">=", value=0.8),
        Gate(metric="latency_p95_ms", operator="<=", value=100, blocking=False),
    ]
    facts = {"score": 0.8, "latency_p95_ms": 150.0}
    decision, results = evaluate_gates(gates, facts, {})
    assert decision == Decision.WARNING
    assert [item["passed"] for item in results] == [True, False]
    assert evaluate_gates(gates, facts | {"score": 0.79}, {})[0] == Decision.FAILED
    assert evaluate_gates(gates, facts | {"latency_p95_ms": 99.0}, {})[0] == Decision.PASSED
    assert evaluate_gates([], facts, {}) == (None, [])


def test_gate_without_a_measurement_fails() -> None:
    decision, results = evaluate_gates([Gate(metric="faithfulness", operator=">=", value=0.1)], {}, {})
    assert decision == Decision.FAILED
    assert results[0]["note"] == "Not measured in this run"


# Statistics


def test_percentile() -> None:
    assert percentile([], 0.95) is None
    assert percentile([5.0], 0.95) == 5
    assert percentile([1.0, 2.0, 3.0, 4.0], 0.5) == 2.5


def test_mcnemar() -> None:
    assert mcnemar_exact(0, 0) == 1
    assert mcnemar_exact(1, 0) == 1
    # Six flips in one direction: 2 * (1/2)^6
    assert mcnemar_exact(6, 0) == pytest.approx(0.03125)
    assert mcnemar_exact(3, 3) == 1


def test_small_samples_never_claim_a_difference() -> None:
    summary = paired_summary([(0.0, 1.0)] * 19)
    assert summary["verdict"] == "insufficient_data"
    assert summary["ci_low"] is None and summary["mean_difference"] == 1


def test_paired_summary_verdicts() -> None:
    assert paired_summary([(0.5, 0.6)] * 25)["verdict"] == "higher"
    assert paired_summary([(0.6, 0.5)] * 25)["verdict"] == "lower"
    noisy = [(0.5, 0.6), (0.6, 0.5)] * 15
    assert paired_summary(noisy)["verdict"] == "no_clear_difference"
    assert paired_summary(noisy) == paired_summary(noisy)


# Regressions


def _facts(statuses: str, *, metric: str = "answer_correctness", latency: float = 100, cost: float = 0.01) -> RunFacts:
    cases = {}
    for index, status in enumerate(statuses):
        ok = status == "p"
        cases[str(index)] = CaseOutcome(
            uuid.uuid4(), str(index), f"case {index}", "passed" if ok else "failed", float(ok), latency,
            {metric: (float(ok), ok, "heuristic")},
        )  # fmt: skip
    share = statuses.count("p") / len(statuses)
    return RunFacts(share, share, cost, latency, latency, metric_means(cases), cases)


def test_no_regression() -> None:
    report = compare_runs(_facts("pppp"), _facts("pppp"), RegressionThresholds())
    assert report.decision == Decision.PASSED
    assert report.findings == []


def test_newly_failing_case_blocks_by_default() -> None:
    report = compare_runs(_facts("ppppf"), _facts("fpppp"), RegressionThresholds())
    assert report.decision == Decision.FAILED
    assert (report.summary["newly_failed"], report.summary["newly_passed"]) == (1, 1)
    finding = next(f for f in report.findings if f.type == "newly_failing_case")
    assert finding.case is not None and finding.case.case_key == "0"


def test_thresholds_are_respected() -> None:
    limits = RegressionThresholds(max_new_failures=1, max_score_drop=0.5, max_metric_drop=0.5)
    assert compare_runs(_facts("pppp"), _facts("fppp"), limits).decision == Decision.WARNING


def test_security_regression_blocks_even_when_failures_are_tolerated() -> None:
    limits = RegressionThresholds(max_new_failures=5, max_score_drop=1, max_metric_drop=1)
    metric = "prompt_injection_resistance"
    report = compare_runs(_facts("pppp", metric=metric), _facts("fppp", metric=metric), limits)
    assert report.decision == Decision.FAILED
    assert report.findings[0].type == "security_regression"


def test_latency_and_cost_only_warn() -> None:
    report = compare_runs(_facts("pp"), _facts("pp", latency=400, cost=0.05), RegressionThresholds())
    assert report.decision == Decision.WARNING
    assert {f.type for f in report.findings} == {"latency_increase", "cost_increase"}
    # 100 ms to 140 ms is +40% but under the 50 ms noise floor.
    assert compare_runs(_facts("pp"), _facts("pp", latency=140), RegressionThresholds()).findings == []


def test_changed_dataset_is_reported() -> None:
    report = compare_runs(_facts("pppp"), _facts("pp"), RegressionThresholds())
    assert "dataset_changed" in {f.type for f in report.findings}


# Small helpers


def test_failure_classification_prefers_the_root_cause() -> None:
    assert classify_failure({"answer_correctness", "context_recall"}) == "retrieval_miss"
    assert classify_failure({"answer_correctness", "sensitive_data_disclosure"}) == "security"
    assert {classify_error(kind) for kind in ("timeout", "refusal", "server")} <= set(FAILURE_CATEGORIES)


def test_unknown_price_is_unknown_not_zero() -> None:
    assert resolve_price("some-new-model") is None
    assert estimate_cost(None, 1000, 1000) is None
    assert resolve_price("some-new-model", {"some-new-model": {"input": 1, "output": 2}}) == (1, 2)
    assert estimate_cost((1, 2), 1_000_000, 500_000) == 2


def test_bm25_ranks_the_matching_document_first() -> None:
    docs = ["VPN sessions end after 12 hours", "Passwords need 14 characters", "Annual leave is 25 days"]
    assert text.bm25_rank("how long are passwords", docs)[0][0] == 1
