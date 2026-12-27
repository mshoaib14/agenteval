"""Parses uploaded datasets and reports problems by line, so a file can be fixed in one pass."""

import json
from typing import Any

from pydantic import ValidationError

from app.core.exceptions import InvalidInputError
from app.schemas.cases import CasePayload
from app.schemas.workspace import ImportIssue

MAX_CASES = 10_000
MAX_ISSUES = 100
_ALIASES = {"question": "input", "prompt": "input", "query": "input", "expected": "expected_output",
            "answer": "expected_output", "ground_truth": "reference_answer", "contexts": "context"}  # fmt: skip


def parse_cases(raw: bytes, format_: str) -> tuple[list[CasePayload], list[ImportIssue]]:
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise InvalidInputError("The file is not UTF-8 text.") from exc
    if not text.strip():
        raise InvalidInputError("The file is empty.")
    issues: list[ImportIssue] = []
    records: list[tuple[str, Any]] = []
    if format_ == "jsonl":
        for number, line in enumerate(text.splitlines(), start=1):
            if not line.strip():
                continue
            try:
                records.append((f"line {number}", json.loads(line)))
            except (ValueError, RecursionError) as exc:
                issues.append(ImportIssue(location=f"line {number}", message=f"Not valid JSON: {exc}"))
    else:
        try:
            data = json.loads(text)
        except (ValueError, RecursionError) as exc:
            raise InvalidInputError(f"The file is not valid JSON: {exc}") from exc
        if isinstance(data, dict):
            data = data.get("cases") or data.get("test_cases")
        if not isinstance(data, list):
            raise InvalidInputError('Expected a JSON array of cases, or an object with a "cases" array.')
        records = [(f"case {number}", item) for number, item in enumerate(data, start=1)]
    if len(records) > MAX_CASES:
        raise InvalidInputError(f"The file has {len(records)} cases. The limit is {MAX_CASES} per import.")

    cases = []
    for location, record in records:
        if not isinstance(record, dict):
            issues.append(ImportIssue(location=location, message="Expected a JSON object."))
            continue
        try:
            cases.append(CasePayload.model_validate(_apply_aliases(record)))
        except ValidationError as exc:
            for error in exc.errors(include_url=False, include_context=False):
                path = ".".join(str(part) for part in error["loc"]) or "case"
                message = "Unknown field" if error["type"] == "extra_forbidden" else error["msg"]
                issues.append(ImportIssue(location=location, message=f"{path}: {message}"))
    return cases, issues[:MAX_ISSUES]


def _apply_aliases(record: dict[str, Any]) -> dict[str, Any]:
    """Accept common names from other tools when the native name is absent."""
    result = {key: value for key, value in record.items() if value is not None and key not in ("id", "position")}
    result.pop("updated_at", None)
    for alias, name in _ALIASES.items():
        if alias in result and name not in result:
            result[name] = result.pop(alias)
    return result
