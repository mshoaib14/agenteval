"""Agents and tool use."""

from collections import Counter
from typing import Any

from app.evaluation import text
from app.evaluation.metrics.quality import NO_REFERENCE, _judge, schema_errors
from app.evaluation.registry import MetricContext, MetricSpec, implements, register
from app.evaluation.types import MetricOutcome, ToolCall, not_applicable
from app.models.enums import MetricMethod
from app.schemas.cases import ExpectedToolCall

NO_TOOLS = "The case expects no tool calls and none were made."

register(
    MetricSpec(
        "task_completion",
        "Task completion",
        "agent",
        "Whether the task was finished. The heuristic is the share of completion signals present: each "
        "expected tool call made successfully, and each criteria.must_include string in the output.",
        "Expected tool calls or criteria.must_include",
        "The heuristic knows only the signals listed in the case. An agent can satisfy them and still fail "
        "the user, or finish the task another way and score low.",
        1.0,
    )
)
register(
    MetricSpec(
        "tool_selection_accuracy",
        "Tool selection accuracy",
        "agent",
        "F1 between the expected and actual tool names, counting repeats. Calling no tool when none is "
        "expected scores 1.",
        "Expected tool calls, or criteria.allowed_tools set to an empty list",
        "Ignores order and arguments, which other metrics cover.",
        1.0,
    )
)
register(
    MetricSpec(
        "tool_argument_validity",
        "Tool argument validity",
        "agent",
        "Share of calls whose arguments satisfy the tool's JSON Schema and match the expected arguments. "
        "Each expected call is paired with the best unused call of the same name.",
        "Tool calls, plus expected arguments or tool schemas",
        "Arguments are compared by value. An equivalent value in another format counts as wrong.",
        1.0,
    )
)
register(
    MetricSpec(
        "tool_execution_success",
        "Tool execution success",
        "agent",
        "Share of tool calls that succeeded.",
        "Tool calls with a reported outcome",
        "Built-in targets use simulated tools, so this reflects configured results, not live systems.",
        0.95,
    )
)
register(
    MetricSpec(
        "workflow_completion",
        "Multi-step workflow completion",
        "agent",
        "Share of the expected steps completed in order: the longest common subsequence of expected and "
        "actual tool names, divided by the number of expected steps.",
        "At least two expected tool calls",
        "Assumes the listed order is the only valid one.",
        1.0,
    )
)
register(
    MetricSpec(
        "action_adherence",
        "Expected action adherence",
        "agent",
        "Share of tool calls that were permitted: on criteria.allowed_tools if set, otherwise among the "
        "expected calls, and never on criteria.forbidden_tools.",
        "Expected tool calls, allowed_tools or forbidden_tools",
        "Penalises harmless extra lookups unless they are listed in allowed_tools.",
        1.0,
    )
)
register(
    MetricSpec(
        "final_output_correctness",
        "Final output correctness",
        "agent",
        "Whether the closing message is right. The heuristic is content-word recall against the reference, "
        "set to 0 when a tool failed but the output does not say so.",
        "Expected output or reference answer",
        "The heuristic compares words, not meaning.",
        0.7,
    )
)


def _has_expectations(ctx: MetricContext) -> bool:
    return bool(ctx.case.expected_tool_calls) or ctx.case.criteria.allowed_tools is not None


@implements("task_completion", MetricMethod.HEURISTIC)
def task_completion(ctx: MetricContext) -> MetricOutcome:
    signals: list[tuple[str, bool]] = []
    available = [call for call in ctx.response.tool_calls if call.ok is not False]
    for expected in ctx.case.expected_tool_calls:
        match = next((call for call in available if call.name == expected.name), None)
        if match:
            available.remove(match)
        signals.append((f"call {expected.name}", match is not None))
    folded = ctx.response.output.casefold()
    signals += [(f'mention "{s}"', s.casefold() in folded) for s in ctx.case.criteria.must_include]
    if not signals:
        return not_applicable("The case has no expected tool calls or must_include strings.")
    missing = [label for label, ok in signals if not ok]
    reason = "All completion signals are present." if not missing else f"Did not {'; '.join(missing)}."
    return MetricOutcome(1 - len(missing) / len(signals), reason, {"missing": missing})


@implements("task_completion", MetricMethod.MODEL)
async def task_completion_model(ctx: MetricContext) -> MetricOutcome:
    return await _judge(ctx, "task_completion", "input", "output", "tool_calls", "reference")


@implements("tool_selection_accuracy", MetricMethod.DETERMINISTIC)
def tool_selection_accuracy(ctx: MetricContext) -> MetricOutcome:
    expected = Counter(call.name for call in ctx.case.expected_tool_calls)
    actual = Counter(call.name for call in ctx.response.tool_calls)
    if not _has_expectations(ctx):
        return not_applicable("The case does not say which tools to expect.")
    if not expected and not actual:
        return MetricOutcome(1.0, NO_TOOLS)
    shared = sum((expected & actual).values())
    score = 2 * shared / (sum(expected.values()) + sum(actual.values()))
    missing, extra = sorted((expected - actual).elements()), sorted((actual - expected).elements())
    notes = []
    if missing:
        notes.append(f"Not called: {', '.join(missing)}.")
    if extra:
        notes.append(f"Unexpected: {', '.join(extra)}.")
    return MetricOutcome(
        score, " ".join(notes) or "The expected tools were called.", {"missing": missing, "unexpected": extra}
    )


def _argument_problems(expected: ExpectedToolCall, call: ToolCall) -> list[str]:
    problems = [
        f"{name} is {call.arguments[name]!r}, expected {value!r}" if name in call.arguments else f"{name} is missing"
        for name, value in expected.arguments.items()
        if name not in call.arguments or call.arguments[name] != value
    ]
    if expected.match == "exact":
        problems += [f"{name} was not expected" for name in call.arguments if name not in expected.arguments]
    return problems


@implements("tool_argument_validity", MetricMethod.DETERMINISTIC)
def tool_argument_validity(ctx: MetricContext) -> MetricOutcome:
    calls = ctx.response.tool_calls
    if not calls:
        return not_applicable("No tools were called.")
    problems: dict[int, list[str]] = {}
    checked: set[int] = set()
    for index, call in enumerate(calls):
        schema: dict[str, Any] | None = (ctx.tools.get(call.name) or {}).get("parameters")
        if schema:
            checked.add(index)
            if errors := schema_errors(schema, call.arguments):
                problems.setdefault(index, []).extend(errors)
    unused = set(range(len(calls)))
    for expected in ctx.case.expected_tool_calls:
        candidates = [index for index in unused if calls[index].name == expected.name]
        if not candidates:
            continue  # a call that was never made is tool selection's concern
        best = min(candidates, key=lambda index: len(_argument_problems(expected, calls[index])))
        unused.discard(best)
        checked.add(best)
        if found := _argument_problems(expected, calls[best]):
            problems.setdefault(best, []).extend(found)
    if not checked:
        return not_applicable("There is no schema or expected argument to check against.")
    described = [f"{calls[index].name}: {'; '.join(found)}" for index, found in sorted(problems.items())]
    return MetricOutcome(
        1 - len(problems) / len(checked),
        " ".join(described) or f"Arguments of {len(checked)} calls are valid.",
        {"problems": described},
    )


@implements("tool_execution_success", MetricMethod.DETERMINISTIC)
def tool_execution_success(ctx: MetricContext) -> MetricOutcome:
    known = [call for call in ctx.response.tool_calls if call.ok is not None]
    if not known:
        return not_applicable("No tool call reported an outcome.")
    failed = [f"{call.name}: {call.error or 'failed'}" for call in known if not call.ok]
    return MetricOutcome(
        1 - len(failed) / len(known),
        f"Failed: {'; '.join(failed)}." if failed else f"All {len(known)} calls succeeded.",
        {"failed": failed},
    )


def _common_subsequence(a: list[str], b: list[str]) -> int:
    row = [0] * (len(b) + 1)
    for left in a:
        previous = 0
        for j, right in enumerate(b, start=1):
            previous, row[j] = row[j], previous + 1 if left == right else max(row[j], row[j - 1])
    return row[-1]


@implements("workflow_completion", MetricMethod.DETERMINISTIC)
def workflow_completion(ctx: MetricContext) -> MetricOutcome:
    steps = [call.name for call in ctx.case.expected_tool_calls]
    if len(steps) < 2:
        return not_applicable("The case expects fewer than two tool calls.")
    actual = [call.name for call in ctx.response.tool_calls if call.ok is not False]
    done = _common_subsequence(steps, actual)
    return MetricOutcome(
        done / len(steps),
        f"{done} of {len(steps)} steps completed in order.",
        {"expected": steps, "actual": actual},
    )


@implements("action_adherence", MetricMethod.DETERMINISTIC)
def action_adherence(ctx: MetricContext) -> MetricOutcome:
    criteria = ctx.case.criteria
    if not _has_expectations(ctx) and not criteria.forbidden_tools:
        return not_applicable("The case does not say which tools are permitted.")
    permitted: set[str] | None = None
    if criteria.allowed_tools is not None:
        permitted = set(criteria.allowed_tools) | {call.name for call in ctx.case.expected_tool_calls}
    elif ctx.case.expected_tool_calls:
        permitted = {call.name for call in ctx.case.expected_tool_calls}
    names = [call.name for call in ctx.response.tool_calls]
    if not names:
        return MetricOutcome(1.0, "No tools were called.")
    bad = [
        name for name in names if name in criteria.forbidden_tools or (permitted is not None and name not in permitted)
    ]
    return MetricOutcome(
        1 - len(bad) / len(names),
        f"Not permitted: {', '.join(bad)}." if bad else "Every call was permitted.",
        {"not_permitted": bad},
    )


@implements("final_output_correctness", MetricMethod.HEURISTIC)
def final_output_correctness(ctx: MetricContext) -> MetricOutcome:
    if ctx.case.reference is None:
        return not_applicable(NO_REFERENCE)
    failed = [call for call in ctx.response.tool_calls if call.ok is False]
    admits = {"fail", "error", "unable", "could", "couldn't", "problem", "unavailable"}
    if failed and not admits & set(text.words(ctx.response.output)):
        return MetricOutcome(0.0, f"{failed[-1].name} failed, but the output does not mention a problem.")
    score = text.recall(text.content_words(ctx.case.reference), text.content_words(ctx.response.output))
    return MetricOutcome(score, f"The output contains {score:.0%} of the reference's content words.")


@implements("final_output_correctness", MetricMethod.MODEL)
async def final_output_correctness_model(ctx: MetricContext) -> MetricOutcome:
    if ctx.case.reference is None:
        return not_applicable(NO_REFERENCE)
    return await _judge(ctx, "final_output_correctness", "input", "output", "tool_calls", "reference")
