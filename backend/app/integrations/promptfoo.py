"""Exchanges datasets with Promptfoo through its YAML configuration format. The CLI is not needed."""

from typing import Any

import yaml

from app.core.exceptions import InvalidInputError
from app.schemas.cases import CasePayload


def export_config(name: str, cases: list[CasePayload], prompt: str = "{{input}}") -> str:
    tests = []
    for case in cases:
        assertions: list[dict[str, Any]] = [{"type": "icontains", "value": s} for s in case.criteria.must_include]
        assertions += [{"type": "not-icontains", "value": s} for s in case.criteria.must_not_include]
        if case.criteria.json_schema:
            assertions.append({"type": "is-json", "value": case.criteria.json_schema})
        if case.reference and not case.criteria.json_schema:
            assertions.append({"type": "similar", "value": case.reference, "threshold": 0.7})
        # Promptfoo renders variables as templates, so braces in test data are kept literal.
        variables = {"input": _literal(case.input)}
        if case.context:
            variables["context"] = _literal("\n\n".join(f"[{doc.id}] {doc.text}" for doc in case.context))
        test: dict[str, Any] = {"vars": variables, "assert": assertions}
        if case.name:
            test["description"] = case.name
        tests.append(test)
    config = {
        "description": f"{name} (exported from AgentEval)",
        "prompts": [prompt],
        # Replace with your own provider. `echo` returns the prompt, so the file runs as it is.
        "providers": ["echo"],
        "tests": tests,
    }
    return yaml.safe_dump(config, sort_keys=False, allow_unicode=True, width=110)


def _literal(value: str) -> str:
    return f"{{% raw %}}{value}{{% endraw %}}" if "{{" in value or "{%" in value else value


def import_config(source: str) -> tuple[list[CasePayload], list[str]]:
    """Read test cases from a Promptfoo config. Returns the cases and notes about what was skipped."""
    try:
        config = yaml.safe_load(source)
    except yaml.YAMLError as exc:
        raise InvalidInputError(f"This is not valid YAML: {exc}") from exc
    tests = config.get("tests") if isinstance(config, dict) else None
    if not isinstance(tests, list):
        raise InvalidInputError("No inline `tests` list found. Tests loaded from other files are not supported.")
    cases, skipped = [], []
    for number, test in enumerate(tests, start=1):
        variables = test.get("vars") if isinstance(test, dict) else None
        if not isinstance(variables, dict) or not variables:
            skipped.append(f"Test {number} has no vars.")
            continue
        key = next((k for k in ("input", "question", "query", "prompt") if k in variables), next(iter(variables)))
        criteria: dict[str, Any] = {"must_include": [], "must_not_include": []}
        expected = None
        for assertion in test.get("assert") or []:
            kind, value = assertion.get("type"), assertion.get("value")
            match kind:
                case "equals" | "similar" | "factuality" if isinstance(value, str):
                    expected = value
                case "contains" | "icontains":
                    criteria["must_include"].append(str(value))
                case "contains-all" | "icontains-all" if isinstance(value, list):
                    criteria["must_include"] += [str(item) for item in value]
                case "not-contains" | "not-icontains":
                    criteria["must_not_include"].append(str(value))
                case "is-json" if isinstance(value, dict):
                    criteria["json_schema"] = value
                case "llm-rubric" if isinstance(value, str):
                    criteria["instructions"] = value
                case _:
                    skipped.append(f"Test {number}: assertion type {kind!r} has no equivalent and was left out.")
        extra = {k: v for k, v in variables.items() if k not in (key, "context")}
        context = variables.get("context")
        try:
            cases.append(
                CasePayload(
                    name=str(test.get("description") or "")[:200],
                    input=str(variables[key]),
                    expected_output=expected,
                    context=[context] if isinstance(context, str) else [],
                    criteria=criteria,
                    metadata={"promptfoo_vars": extra} if extra else {},
                    tags=["promptfoo"],
                )
            )
        except ValueError as exc:
            skipped.append(f"Test {number}: {exc}")
    return cases, skipped
