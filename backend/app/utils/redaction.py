"""Best-effort removal of credentials from logs and error text."""

import re
from typing import Any

_SENSITIVE_KEYS = re.compile(r"(authorization|api[-_]?key|secret|password|token|cookie|credential)s?$", re.IGNORECASE)
# Token *counts* are metrics, not credentials.
_SAFE_KEYS = {"input_tokens", "output_tokens", "total_tokens", "max_tokens"}
_TOKEN_PATTERNS = re.compile(
    r"(sk-ant-[A-Za-z0-9_-]{8,}|sk-[A-Za-z0-9_-]{16,}|aev_[A-Za-z0-9_-]{16,}|gh[pousr]_[A-Za-z0-9]{20,}"
    r"|github_pat_[A-Za-z0-9_]{20,}|pk-lf-[a-z0-9-]{8,}|sk-lf-[a-z0-9-]{8,}|Bearer\s+[A-Za-z0-9._~+/=-]{12,}"
    r"|eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{5,})"
)
REDACTED = "[redacted]"


def redact_text(text: str) -> str:
    return _TOKEN_PATTERNS.sub(REDACTED, text)


def redact(value: Any, *, key: str | None = None) -> Any:
    if key and key not in _SAFE_KEYS and _SENSITIVE_KEYS.search(key) and value is not None:
        return REDACTED
    if isinstance(value, dict):
        return {k: redact(v, key=str(k)) for k, v in value.items()}
    if isinstance(value, list | tuple):
        return [redact(v) for v in value]
    if isinstance(value, str):
        return redact_text(value)
    return value
