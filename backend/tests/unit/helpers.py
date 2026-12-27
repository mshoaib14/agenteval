from typing import Any

from app.evaluation.registry import MetricContext, get_metric
from app.evaluation.types import MetricOutcome, TargetResponse, ToolCall
from app.models.enums import MetricMethod
from app.schemas.cases import CasePayload


def context(
    output: str = "",
    *,
    case: dict[str, Any] | None = None,
    calls: list[ToolCall] | None = None,
    docs: dict[str, str] | None = None,
    **extra: Any,
) -> MetricContext:
    return MetricContext(
        case=CasePayload(**{"input": "question", **(case or {})}),
        response=TargetResponse(
            output=output,
            tool_calls=calls or [],
            contexts=[{"id": key, "text": value} for key, value in (docs or {}).items()],
        ),
        **extra,
    )


def measure(key: str, output: str = "", **kwargs: Any) -> MetricOutcome:
    """Run the metric's offline implementation."""
    spec = get_metric(key)
    method = next(m for m in spec.methods if m != MetricMethod.MODEL)
    outcome = spec.implementations[method](context(output, **kwargs))
    assert isinstance(outcome, MetricOutcome)
    return outcome


def call(name: str, ok: bool | None = True, **arguments: Any) -> ToolCall:
    return ToolCall(name=name, arguments=arguments, ok=ok, error=None if ok is not False else "boom")
