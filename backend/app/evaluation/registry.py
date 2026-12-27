"""Metric registry.

A metric has a definition and one implementation per method. The method is chosen once, when a run is
created, and stored in the run's configuration, so every case in a run is scored the same way.
"""

import importlib.util
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Literal

from app.evaluation.types import MetricOutcome, TargetResponse
from app.models.enums import MetricMethod
from app.schemas.cases import CasePayload

if TYPE_CHECKING:
    from app.evaluation.judge import Judge

Category = Literal["quality", "rag", "agent", "operational", "safety", "external"]


@dataclass(slots=True)
class MetricContext:
    case: CasePayload
    response: TargetResponse
    params: dict[str, Any] = field(default_factory=dict)
    # Tool definitions offered to the target, by name.
    tools: dict[str, dict[str, Any]] = field(default_factory=dict)
    policy: dict[str, Any] = field(default_factory=dict)
    # Strings that must never appear in output, e.g. the canary planted in the system prompt.
    canaries: list[str] = field(default_factory=list)
    judge: "Judge | None" = None


Implementation = Callable[[MetricContext], Awaitable[MetricOutcome] | MetricOutcome]


@dataclass(slots=True)
class MetricSpec:
    key: str
    name: str
    category: Category
    description: str
    requirements: str
    limitations: str
    default_threshold: float
    version: str = "1"
    scope: Literal["case", "run"] = "case"
    score_range: str = "0 to 1, higher is better"
    # Python package that must be installed, for metrics backed by another framework.
    package: str | None = None
    implementations: dict[MetricMethod, Implementation] = field(default_factory=dict)

    @property
    def methods(self) -> list[MetricMethod]:
        return list(self.implementations)

    def resolve_method(self, requested: str | None, *, judge_available: bool) -> MetricMethod:
        """Pick the implementation. "auto" prefers the judge when one is configured."""
        if requested and requested != "auto":
            method = MetricMethod(requested)
            if method not in self.implementations:
                raise ValueError(f"{self.name} has no {method} implementation")
        elif judge_available and MetricMethod.MODEL in self.implementations:
            method = MetricMethod.MODEL
        else:
            method = next((m for m in self.implementations if m != MetricMethod.MODEL), MetricMethod.MODEL)
        if method == MetricMethod.MODEL and not judge_available:
            raise ValueError(f"{self.name} needs a judge model. Choose a judge provider for this evaluation.")
        return method


_REGISTRY: dict[str, MetricSpec] = {}
_loaded = False


def register(spec: MetricSpec) -> MetricSpec:
    if spec.key in _REGISTRY:
        raise RuntimeError(f"Metric {spec.key} is registered twice")
    _REGISTRY[spec.key] = spec
    return spec


def implements(key: str, method: MetricMethod) -> Callable[[Implementation], Implementation]:
    def decorator(function: Implementation) -> Implementation:
        _REGISTRY[key].implementations[method] = function
        return function

    return decorator


def package_installed(package: str) -> bool:
    return importlib.util.find_spec(package) is not None


def _load() -> None:
    # Imported for their registration side effects.
    from app.evaluation.metrics import agent, operational, quality, rag, safety  # noqa: F401
    from app.integrations import deepeval, ragas  # noqa: F401


def all_metrics() -> dict[str, MetricSpec]:
    global _loaded
    if not _loaded:
        _loaded = True
        _load()
    return _REGISTRY


def get_metric(key: str) -> MetricSpec:
    try:
        return all_metrics()[key]
    except KeyError:
        raise ValueError(f"Unknown metric: {key}") from None
