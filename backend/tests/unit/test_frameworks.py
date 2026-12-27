"""DeepEval and Ragas are optional. These run the real libraries when installed, without network access."""

import json
from typing import Any

import pytest

from app.evaluation.judge import Judge
from app.evaluation.registry import get_metric, package_installed
from app.models.enums import MetricMethod
from app.providers.base import Completion, CompletionRequest
from tests.unit.helpers import context


@pytest.mark.skipif(not package_installed("ragas"), reason="ragas is not installed")
def test_ragas_string_similarity() -> None:
    spec = get_metric("ragas.string_similarity")
    implementation = spec.implementations[MetricMethod.DETERMINISTIC]

    async def score(output: str) -> float | None:
        result: Any = implementation(context(output, case={"reference_answer": "Paris is the capital"}))
        return (await result if hasattr(result, "__await__") else result).score

    import asyncio

    assert asyncio.run(score("Paris is the capital")) == pytest.approx(1)
    assert (asyncio.run(score("Bananas")) or 0) < 0.4


class ScriptedJudge:
    """Answers every structured request with values that fit its schema."""

    name = "scripted"

    def __init__(self) -> None:
        self.requests: list[CompletionRequest] = []

    async def complete(self, request: CompletionRequest) -> Completion:
        self.requests.append(request)
        schema = request.json_schema or {}
        body = json.dumps(self._fill(schema, schema.get("$defs", {})))
        return Completion(body, [], 10, 5, "end_turn", "scripted")

    def _fill(self, schema: dict[str, Any], defs: dict[str, Any]) -> Any:
        if "$ref" in schema:
            return self._fill(defs[schema["$ref"].rsplit("/", 1)[1]], defs)
        if "enum" in schema:
            return schema["enum"][0]
        if "anyOf" in schema:
            return self._fill(schema["anyOf"][0], defs)
        match schema.get("type"):
            case "object":
                return {key: self._fill(value, defs) for key, value in schema.get("properties", {}).items()}
            case "array":
                return [self._fill(schema.get("items", {}), defs)]
            case "integer" | "number":
                return 1
            case "boolean":
                return True
            case _:
                return "yes"

    async def validate(self) -> str:
        return "ok"

    async def aclose(self) -> None:
        return None


@pytest.mark.parametrize("key", ["deepeval.answer_relevancy", "deepeval.faithfulness", "ragas.faithfulness"])
async def test_framework_metrics_use_our_judge(key: str) -> None:
    spec = get_metric(key)
    if not package_installed(spec.package or ""):
        pytest.skip(f"{spec.package} is not installed")
    judge = ScriptedJudge()
    ctx = context(
        "Paris is the capital of France.",
        case={"input": "Capital of France?", "reference_answer": "Paris"},
        docs={"d1": "Paris is the capital of France."},
        judge=Judge(judge, "scripted-model"),
    )
    outcome: Any = await spec.implementations[MetricMethod.MODEL](ctx)  # type: ignore[misc]
    assert outcome.score == 1 and judge.requests
