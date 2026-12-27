"""Data passed between targets, metrics and the engine."""

from dataclasses import asdict, dataclass, field
from typing import Any

from app.models.enums import MetricMethod


@dataclass(slots=True)
class ToolCall:
    name: str
    arguments: dict[str, Any]
    result: Any = None
    ok: bool | None = None  # None: the target did not report an outcome
    error: str | None = None
    executed: bool = True


@dataclass(slots=True)
class TraceStep:
    type: str  # retrieval | llm | tool | guardrail | http
    name: str
    offset_ms: float
    duration_ms: float
    details: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class TargetResponse:
    """What the system under test did for one case."""

    output: str
    contexts: list[dict[str, Any]] = field(default_factory=list)
    tool_calls: list[ToolCall] = field(default_factory=list)
    trace: list[TraceStep] = field(default_factory=list)
    input_tokens: int = 0
    output_tokens: int = 0
    # Set by targets that know their own cost or latency; otherwise the engine works them out.
    reported_cost_usd: float | None = None
    reported_latency_ms: float | None = None
    stop_reason: str | None = None
    model: str | None = None

    def tool_calls_json(self) -> list[dict[str, Any]]:
        return [asdict(call) for call in self.tool_calls]

    def trace_json(self) -> list[dict[str, Any]]:
        return [asdict(step) for step in self.trace]


@dataclass(slots=True)
class MetricOutcome:
    """score is 0-1, higher is better. None means the metric did not apply; reason says why."""

    score: float | None
    reason: str
    details: dict[str, Any] = field(default_factory=dict)
    method: MetricMethod | None = None
    judge_model: str | None = None
    judge_prompt_version: str | None = None


def not_applicable(reason: str) -> MetricOutcome:
    return MetricOutcome(score=None, reason=reason)
