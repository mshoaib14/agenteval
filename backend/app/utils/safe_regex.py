"""Regular expressions supplied by users, run with a time limit so they cannot hang a worker."""

import regex

TIMEOUT_SECONDS = 0.25
MAX_PATTERN_LENGTH = 500


def validate_pattern(pattern: str) -> str:
    if len(pattern) > MAX_PATTERN_LENGTH:
        raise ValueError(f"Pattern is longer than {MAX_PATTERN_LENGTH} characters")
    try:
        regex.compile(pattern)
    except regex.error as exc:
        raise ValueError(f"Invalid regular expression: {exc}") from exc
    return pattern


def safe_search(pattern: str, text: str) -> "regex.Match[str] | None":
    """Case-insensitive search. Raises ValueError when the pattern is invalid or too slow."""
    try:
        return regex.search(pattern, text, flags=regex.IGNORECASE, timeout=TIMEOUT_SECONDS)
    except TimeoutError as exc:
        raise ValueError(f"Pattern took longer than {TIMEOUT_SECONDS}s to match: {pattern[:80]}") from exc
    except regex.error as exc:
        raise ValueError(f"Invalid regular expression: {exc}") from exc
