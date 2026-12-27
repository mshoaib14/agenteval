"""Paired statistics for comparing two runs over the same cases."""

import math
import random
from typing import Any

# Below this many paired cases, intervals are too wide and too unstable to call a difference real.
MIN_PAIRS = 20
_RESAMPLES = 2000


def percentile(values: list[float], fraction: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    rank = (len(ordered) - 1) * fraction
    low = math.floor(rank)
    high = min(low + 1, len(ordered) - 1)
    return ordered[low] + (ordered[high] - ordered[low]) * (rank - low)


def mean(values: list[float]) -> float | None:
    return sum(values) / len(values) if values else None


def bootstrap_interval(differences: list[float]) -> tuple[float, float]:
    """95% percentile bootstrap interval for the mean difference. Seeded, so results are repeatable."""
    generator = random.Random(1729)
    size = len(differences)
    means = [sum(generator.choices(differences, k=size)) / size for _ in range(_RESAMPLES)]
    return percentile(means, 0.025) or 0.0, percentile(means, 0.975) or 0.0


def mcnemar_exact(newly_failed: int, newly_passed: int) -> float:
    """Two-sided exact McNemar p-value: could this many flips in one direction be chance?"""
    total = newly_failed + newly_passed
    if total == 0:
        return 1.0
    tail = sum(math.comb(total, k) for k in range(min(newly_failed, newly_passed) + 1)) / 2**total
    return min(1.0, 2 * tail)


def paired_summary(pairs: list[tuple[float, float]]) -> dict[str, Any]:
    differences = [candidate - baseline for baseline, candidate in pairs]
    summary: dict[str, Any] = {
        "pairs": len(pairs),
        "mean_difference": mean(differences),
        "ci_low": None,
        "ci_high": None,
        "verdict": "insufficient_data",
    }
    if len(pairs) >= MIN_PAIRS:
        low, high = bootstrap_interval(differences)
        summary["ci_low"], summary["ci_high"] = low, high
        summary["verdict"] = "higher" if low > 0 else "lower" if high < 0 else "no_clear_difference"
    return summary
