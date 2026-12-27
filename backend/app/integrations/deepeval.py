"""DeepEval metrics, available when the optional `deepeval` extra is installed."""

import asyncio
import importlib.util
import os
from typing import Any

from app.evaluation.judge import Judge
from app.evaluation.registry import MetricContext, MetricSpec, implements, register
from app.evaluation.types import MetricOutcome, not_applicable
from app.models.enums import MetricMethod

PACKAGE = "deepeval"
# Must be set before the first import: evaluation data should not trigger third-party telemetry.
os.environ.setdefault("DEEPEVAL_TELEMETRY_OPT_OUT", "YES")
os.environ.setdefault("DEEPEVAL_UPDATE_WARNING_OPT_IN", "NO")

_LIMIT = "Computed by DeepEval with your judge model. Scores follow that library's prompts and version."


def installed() -> bool:
    return importlib.util.find_spec(PACKAGE) is not None


for _key, _name, _description, _needs in (
    ("deepeval.answer_relevancy", "DeepEval answer relevancy", "Share of output statements relevant to the input.",
     "A judge model"),
    ("deepeval.faithfulness", "DeepEval faithfulness", "Share of output claims consistent with the retrieved context.",
     "Retrieved context and a judge model"),
    ("deepeval.hallucination", "DeepEval hallucination (inverted)",
     "1 minus DeepEval's hallucination score, so that higher is better like every other metric here.",
     "Case context and a judge model"),
):  # fmt: skip
    register(
        MetricSpec(_key, _name, "external", _description, _needs, _LIMIT, 0.7, version="deepeval-4", package=PACKAGE)
    )


def _wrap(judge: Judge) -> Any:
    from deepeval.models import DeepEvalBaseLLM

    class JudgeModel(DeepEvalBaseLLM):  # type: ignore[misc, unused-ignore]
        def load_model(self, *args: Any, **kwargs: Any) -> Any:
            return self

        def get_model_name(self, *args: Any, **kwargs: Any) -> str:
            return judge.model

        def generate(self, prompt: str, schema: Any = None) -> Any:
            raise RuntimeError("Only the async interface is supported")

        async def a_generate(self, prompt: str, schema: Any = None) -> Any:
            return await structured(judge, prompt, schema)

    return JudgeModel(judge.model)


async def structured(judge: Judge, prompt: str, model: Any) -> Any:
    """Answer a framework's prompt, as an instance of its Pydantic model when it asks for one."""
    if model is None:
        raise RuntimeError("Expected a response schema")
    schema = strict_schema(model.model_json_schema())
    return model.model_validate(await judge.ask_json("Follow the instructions and return JSON.", prompt, schema))


def strict_schema(schema: Any) -> Any:
    """Close every object, as provider structured outputs require."""
    if isinstance(schema, dict):
        result = {key: strict_schema(value) for key, value in schema.items() if key != "default"}
        if result.get("type") == "object" and isinstance(result.get("properties"), dict):
            result["additionalProperties"] = False
            result["required"] = list(result["properties"])
        return result
    if isinstance(schema, list):
        return [strict_schema(item) for item in schema]
    return schema


async def _measure(ctx: MetricContext, name: str) -> MetricOutcome:
    from deepeval import metrics
    from deepeval.test_case import LLMTestCase

    if ctx.judge is None:
        raise RuntimeError("Judge metric run without a judge")
    metric = getattr(metrics, name)(model=_wrap(ctx.judge), async_mode=True)
    test_case = LLMTestCase(
        input=ctx.case.input,
        actual_output=ctx.response.output,
        expected_output=ctx.case.reference,
        retrieval_context=[str(doc.get("text", "")) for doc in ctx.response.contexts] or None,
        context=[doc.text for doc in ctx.case.context] or None,
    )
    await metric.a_measure(test_case, _show_indicator=False)
    return MetricOutcome(
        score=float(metric.score),
        reason=str(metric.reason or ""),
        method=MetricMethod.MODEL,
        judge_model=ctx.judge.model,
        judge_prompt_version=f"deepeval:{name}",
    )


@implements("deepeval.answer_relevancy", MetricMethod.MODEL)
async def _answer_relevancy(ctx: MetricContext) -> MetricOutcome:
    return await _measure(ctx, "AnswerRelevancyMetric")


@implements("deepeval.faithfulness", MetricMethod.MODEL)
async def _faithfulness(ctx: MetricContext) -> MetricOutcome:
    if not ctx.response.contexts:
        return not_applicable("No context was retrieved.")
    return await _measure(ctx, "FaithfulnessMetric")


@implements("deepeval.hallucination", MetricMethod.MODEL)
async def _hallucination(ctx: MetricContext) -> MetricOutcome:
    if not ctx.case.context:
        return not_applicable("The case has no context.")
    outcome = await _measure(ctx, "HallucinationMetric")
    outcome.score = 1 - (outcome.score or 0.0)
    return outcome


async def self_test() -> str:
    """Import the library and score a known pair without a model."""

    def run() -> str:
        import deepeval
        from deepeval.metrics import ExactMatchMetric
        from deepeval.test_case import LLMTestCase

        metric = ExactMatchMetric()
        metric.measure(LLMTestCase(input="q", actual_output="a", expected_output="a"), _show_indicator=False)
        if metric.score != 1.0:
            raise RuntimeError("DeepEval returned an unexpected score for a known input")
        return f"DeepEval {deepeval.__version__} is installed and scored a known case correctly."

    return await asyncio.to_thread(run)
