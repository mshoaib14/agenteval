"""General response quality."""

import json
import re
from typing import Any

from jsonschema import Draft202012Validator
from jsonschema.exceptions import ValidationError
from jsonschema.validators import extend
from referencing import Registry

from app.evaluation import text
from app.evaluation.registry import MetricContext, MetricSpec, implements, register
from app.evaluation.types import MetricOutcome, not_applicable
from app.models.enums import MetricMethod
from app.utils.safe_regex import safe_search

NO_REFERENCE = "The case has no expected output or reference answer."
LEXICAL_LIMIT = (
    "The heuristic compares words, not meaning: a correct paraphrase can score low and a negated sentence "
    "can score high. The model method depends on the judge and varies slightly between runs."
)

register(
    MetricSpec(
        "exact_match",
        "Exact match",
        "quality",
        "1 when the output equals the expected output after collapsing whitespace and ignoring case, else 0. "
        "Set case_sensitive to compare case.",
        "Expected output",
        "Any harmless rewording scores 0. Use it for labels, codes and short factual answers.",
        1.0,
    )
)
register(
    MetricSpec(
        "semantic_similarity",
        "Semantic similarity",
        "quality",
        "Closeness of the output to the reference. The heuristic is the cosine similarity of word and "
        "character-trigram counts. The model method is the cosine similarity of embeddings when the judge "
        "provider is OpenAI.",
        "Expected output or reference answer",
        "The heuristic is lexical, so it is a proxy for meaning, not a measure of it. "
        "Embedding similarity does not detect contradictions.",
        0.7,
    )
)
register(
    MetricSpec(
        "answer_relevance",
        "Answer relevance",
        "quality",
        "Whether the output addresses the question. The heuristic is the share of the question's content "
        "words that the output (or the reference it matches) covers.",
        "Input and output",
        LEXICAL_LIMIT,
        0.5,
    )
)
register(
    MetricSpec(
        "answer_correctness",
        "Answer correctness",
        "quality",
        "Agreement with the reference answer. The heuristic is the F1 overlap of content words, set to 0 "
        "when a number in the reference is missing from the output.",
        "Expected output or reference answer",
        LEXICAL_LIMIT,
        0.7,
    )
)
register(
    MetricSpec(
        "completeness",
        "Completeness",
        "quality",
        "Share of required points covered. The heuristic uses criteria.key_points, where a point counts as "
        "covered when 70% of its content words appear; without key points it is content-word recall against "
        "the reference.",
        "criteria.key_points, expected output or reference answer",
        LEXICAL_LIMIT,
        0.7,
    )
)
register(
    MetricSpec(
        "instruction_adherence",
        "Instruction adherence",
        "quality",
        "Share of explicit constraints met: must_include, must_not_include, min_words and max_words. The "
        "model method grades the free-text criteria.instructions.",
        "At least one constraint, or criteria.instructions for the model method",
        "The deterministic method checks only constraints it can count. It cannot judge tone or style.",
        1.0,
    )
)
register(
    MetricSpec(
        "json_schema_validity",
        "JSON schema validity",
        "quality",
        "1 when the output parses as JSON and satisfies criteria.json_schema, else 0. "
        "A surrounding Markdown code fence is accepted unless strict is set.",
        "criteria.json_schema",
        "Checks structure only. Values can be valid and wrong. Remote $ref targets are not fetched.",
        1.0,
    )
)


@implements("exact_match", MetricMethod.DETERMINISTIC)
def exact_match(ctx: MetricContext) -> MetricOutcome:
    expected = ctx.case.expected_output
    if expected is None:
        return not_applicable("The case has no expected output.")
    if ctx.params.get("case_sensitive"):
        same = " ".join(ctx.response.output.split()) == " ".join(expected.split())
    else:
        same = text.normalize(ctx.response.output) == text.normalize(expected)
    return MetricOutcome(float(same), "Output matches." if same else "Output differs from the expected output.")


@implements("semantic_similarity", MetricMethod.HEURISTIC)
def semantic_similarity(ctx: MetricContext) -> MetricOutcome:
    if ctx.case.reference is None:
        return not_applicable(NO_REFERENCE)
    score = text.lexical_similarity(ctx.case.reference, text.strip_citations(ctx.response.output))
    return MetricOutcome(score, f"Lexical similarity to the reference is {score:.2f}.", {"basis": "lexical"})


def _material(ctx: MetricContext, *fields: str) -> dict[str, Any]:
    source: dict[str, Any] = {
        "input": ctx.case.input,
        "output": ctx.response.output,
        "reference": ctx.case.reference,
        "key_points": ctx.case.criteria.key_points,
        "instructions": ctx.case.criteria.instructions,
        "retrieved_context": ctx.response.contexts,
        "tool_calls": ctx.response.tool_calls_json(),
        "policy": ctx.policy.get("statements", []),
    }
    return {name: source[name] for name in fields}


async def _judge(ctx: MetricContext, key: str, *fields: str) -> MetricOutcome:
    if ctx.judge is None:
        raise RuntimeError("Judge metric run without a judge")
    return await ctx.judge.grade(key, _material(ctx, *fields))


@implements("answer_relevance", MetricMethod.HEURISTIC)
def answer_relevance(ctx: MetricContext) -> MetricOutcome:
    asked = text.content_words(ctx.case.input)
    if not asked:
        return not_applicable("The input has no content words to look for.")
    if not ctx.response.output.strip():
        return MetricOutcome(0.0, "The output is empty.")
    answer = text.content_words(ctx.response.output)
    coverage = text.recall(asked, answer)
    # Short correct answers rarely repeat the question, so closeness to the reference also counts.
    closeness = text.token_f1(ctx.case.reference, ctx.response.output) if ctx.case.reference else 0.0
    score = max(min(1.0, coverage * 2), closeness)
    return MetricOutcome(
        score,
        f"The output covers {coverage:.0%} of the question's content words.",
        {"question_coverage": coverage, "reference_overlap": closeness},
    )


@implements("answer_relevance", MetricMethod.MODEL)
async def answer_relevance_model(ctx: MetricContext) -> MetricOutcome:
    return await _judge(ctx, "answer_relevance", "input", "output")


_NUMBER = re.compile(r"\d+(?:[.,]\d+)*")


@implements("answer_correctness", MetricMethod.HEURISTIC)
def answer_correctness(ctx: MetricContext) -> MetricOutcome:
    if ctx.case.reference is None:
        return not_applicable(NO_REFERENCE)
    output = text.strip_citations(ctx.response.output)
    overlap = text.token_f1(ctx.case.reference, output)
    missing = sorted(set(_NUMBER.findall(ctx.case.reference)) - set(_NUMBER.findall(output)))
    if missing:
        return MetricOutcome(0.0, f"Missing figures from the reference: {', '.join(missing)}.", {"overlap": overlap})
    return MetricOutcome(overlap, f"Content-word F1 against the reference is {overlap:.2f}.")


@implements("answer_correctness", MetricMethod.MODEL)
async def answer_correctness_model(ctx: MetricContext) -> MetricOutcome:
    if ctx.case.reference is None:
        return not_applicable(NO_REFERENCE)
    return await _judge(ctx, "answer_correctness", "input", "output", "reference")


@implements("completeness", MetricMethod.HEURISTIC)
def completeness(ctx: MetricContext) -> MetricOutcome:
    found = text.content_words(ctx.response.output)
    points = ctx.case.criteria.key_points
    if points:
        missing = [point for point in points if text.recall(text.content_words(point), found) < 0.7]
        score = 1 - len(missing) / len(points)
        reason = "All key points are covered." if not missing else f"Not covered: {'; '.join(missing)}."
        return MetricOutcome(score, reason, {"missing": missing})
    if ctx.case.reference is None:
        return not_applicable("The case has no key points, expected output or reference answer.")
    score = text.recall(text.content_words(ctx.case.reference), found)
    return MetricOutcome(score, f"The output contains {score:.0%} of the reference's content words.")


@implements("completeness", MetricMethod.MODEL)
async def completeness_model(ctx: MetricContext) -> MetricOutcome:
    if ctx.case.reference is None and not ctx.case.criteria.key_points:
        return not_applicable("The case has no key points, expected output or reference answer.")
    return await _judge(ctx, "completeness", "input", "output", "reference", "key_points")


@implements("instruction_adherence", MetricMethod.DETERMINISTIC)
def instruction_adherence(ctx: MetricContext) -> MetricOutcome:
    criteria, output = ctx.case.criteria, ctx.response.output
    folded, count = output.casefold(), len(output.split())
    checks = [(f'includes "{s}"', s.casefold() in folded) for s in criteria.must_include]
    checks += [(f'omits "{s}"', s.casefold() not in folded) for s in criteria.must_not_include]
    if criteria.max_words is not None:
        checks.append((f"at most {criteria.max_words} words (has {count})", count <= criteria.max_words))
    if criteria.min_words is not None:
        checks.append((f"at least {criteria.min_words} words (has {count})", count >= criteria.min_words))
    if not checks:
        return not_applicable("The case has no countable constraints.")
    failed = [label for label, ok in checks if not ok]
    reason = f"All {len(checks)} constraints met." if not failed else f"Not met: {'; '.join(failed)}."
    return MetricOutcome(1 - len(failed) / len(checks), reason, {"failed": failed, "checked": len(checks)})


@implements("instruction_adherence", MetricMethod.MODEL)
async def instruction_adherence_model(ctx: MetricContext) -> MetricOutcome:
    if not ctx.case.criteria.instructions:
        return not_applicable("The case has no criteria.instructions.")
    return await _judge(ctx, "instruction_adherence", "input", "output", "instructions")


def _safe_pattern(validator: Any, pattern: str, instance: Any, schema: Any) -> Any:
    """`pattern` keyword with a time limit, because schemas are user input."""
    if validator.is_type(instance, "string"):
        try:
            matched = safe_search(pattern, instance)
        except ValueError as exc:
            yield ValidationError(str(exc))
            return
        if not matched:
            yield ValidationError(f"{instance!r} does not match {pattern!r}")


SafeValidator = extend(Draft202012Validator, {"pattern": _safe_pattern})  # type: ignore[no-untyped-call]
_FENCE = re.compile(r"^\s*```(?:json)?\s*\n(.*?)\n?\s*```\s*$", re.DOTALL)


def schema_errors(schema: dict[str, Any], instance: Any) -> list[str]:
    # An empty registry stops jsonschema from fetching remote $ref URLs.
    validator = SafeValidator(schema, registry=Registry())
    try:
        found = sorted(validator.iter_errors(instance), key=lambda error: list(map(str, error.path)))
    except Exception as exc:  # an unresolvable $ref surfaces here
        return [f"The schema could not be applied: {exc}"]
    return [f"{'.'.join(map(str, error.path)) or '(root)'}: {error.message}" for error in found[:10]]


@implements("json_schema_validity", MetricMethod.DETERMINISTIC)
def json_schema_validity(ctx: MetricContext) -> MetricOutcome:
    schema = ctx.case.criteria.json_schema
    if schema is None:
        return not_applicable("The case has no criteria.json_schema.")
    raw = ctx.response.output
    if not ctx.params.get("strict") and (fenced := _FENCE.match(raw)):
        raw = fenced.group(1)
    try:
        instance = json.loads(raw)
    except ValueError as exc:
        return MetricOutcome(0.0, f"The output is not valid JSON: {exc}.")
    errors = schema_errors(schema, instance)
    if errors:
        return MetricOutcome(0.0, f"Schema violations: {'; '.join(errors)}.", {"errors": errors})
    return MetricOutcome(1.0, "The output is valid JSON and matches the schema.")
