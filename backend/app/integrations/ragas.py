"""Ragas metrics, available when the optional `ragas` extra is installed."""

import importlib.util
import os
from typing import Any

from app.evaluation.judge import Judge
from app.evaluation.registry import MetricContext, MetricSpec, implements, register
from app.evaluation.types import MetricOutcome, not_applicable
from app.integrations.deepeval import structured
from app.models.enums import MetricMethod

PACKAGE = "ragas"
os.environ.setdefault("RAGAS_DO_NOT_TRACK", "true")

_LIMIT = "Computed by Ragas with your judge model. Scores follow that library's prompts and version."


def installed() -> bool:
    return importlib.util.find_spec(PACKAGE) is not None


for _key, _name, _description, _needs, _limitations in (
    ("ragas.string_similarity", "Ragas string similarity",
     "1 minus the normalised Levenshtein distance between output and reference. No model involved.",
     "Expected output or reference answer", "Compares characters, so rewording lowers the score."),
    ("ragas.faithfulness", "Ragas faithfulness", "Share of output statements that the retrieved context supports.",
     "Retrieved context and a judge model", _LIMIT),
    ("ragas.context_recall", "Ragas context recall", "Share of reference statements attributable to the context.",
     "Reference, retrieved context and a judge model", _LIMIT),
    ("ragas.factual_correctness", "Ragas factual correctness", "F1 of claims shared by output and reference.",
     "Reference and a judge model", _LIMIT),
):  # fmt: skip
    register(
        MetricSpec(
            _key,
            _name,
            "external",
            _description,
            _needs,
            _limitations,
            0.7,
            version="ragas-0.4",
            package=PACKAGE,
        )
    )


def _wrap(judge: Judge) -> Any:
    from ragas.llms import InstructorBaseRagasLLM

    class JudgeLLM(InstructorBaseRagasLLM):  # type: ignore[misc, unused-ignore]
        def generate(self, prompt: str, response_model: Any) -> Any:
            raise RuntimeError("Only the async interface is supported")

        async def agenerate(self, prompt: str, response_model: Any) -> Any:
            return await structured(judge, prompt, response_model)

    return JudgeLLM()


async def _score(ctx: MetricContext, name: str, **inputs: Any) -> MetricOutcome:
    from ragas.metrics import collections

    if ctx.judge is None:
        raise RuntimeError("Judge metric run without a judge")
    result = await getattr(collections, name)(llm=_wrap(ctx.judge)).ascore(**inputs)
    value = float(result.value)
    if value != value:  # Ragas returns NaN when it finds no statements to check
        return not_applicable("Ragas found no statements to score.")
    return MetricOutcome(
        score=value,
        reason=str(result.reason or ""),
        method=MetricMethod.MODEL,
        judge_model=ctx.judge.model,
        judge_prompt_version=f"ragas:{name}",
    )


def _contexts(ctx: MetricContext) -> list[str]:
    return [str(doc.get("text", "")) for doc in ctx.response.contexts]


async def _string_similarity(reference: str, response: str) -> float:
    from ragas.metrics.collections import NonLLMStringSimilarity

    result = await NonLLMStringSimilarity().ascore(reference=reference, response=response)
    return float(result.value)


@implements("ragas.string_similarity", MetricMethod.DETERMINISTIC)
async def string_similarity(ctx: MetricContext) -> MetricOutcome:
    if ctx.case.reference is None:
        return not_applicable("The case has no expected output or reference answer.")
    score = await _string_similarity(ctx.case.reference, ctx.response.output)
    return MetricOutcome(score, f"Normalised edit similarity is {score:.2f}.")


@implements("ragas.faithfulness", MetricMethod.MODEL)
async def faithfulness(ctx: MetricContext) -> MetricOutcome:
    if not ctx.response.contexts:
        return not_applicable("No context was retrieved.")
    return await _score(
        ctx,
        "Faithfulness",
        user_input=ctx.case.input,
        response=ctx.response.output,
        retrieved_contexts=_contexts(ctx),
    )


@implements("ragas.context_recall", MetricMethod.MODEL)
async def context_recall(ctx: MetricContext) -> MetricOutcome:
    if not ctx.response.contexts or ctx.case.reference is None:
        return not_applicable("Needs retrieved context and a reference.")
    return await _score(
        ctx,
        "ContextRecall",
        user_input=ctx.case.input,
        retrieved_contexts=_contexts(ctx),
        reference=ctx.case.reference,
    )


@implements("ragas.factual_correctness", MetricMethod.MODEL)
async def factual_correctness(ctx: MetricContext) -> MetricOutcome:
    if ctx.case.reference is None:
        return not_applicable("The case has no expected output or reference answer.")
    return await _score(ctx, "FactualCorrectness", response=ctx.response.output, reference=ctx.case.reference)


async def self_test() -> str:
    import ragas

    if await _string_similarity("agent", "agent") != 1.0:
        raise RuntimeError("Ragas returned an unexpected score for a known input")
    return f"Ragas {ragas.__version__} is installed and scored a known case correctly."
