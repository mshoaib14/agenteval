"""Token prices used for cost estimates, in USD per million tokens.

These are list prices recorded on PRICES_AS_OF and will drift. A provider configuration can override
them. Models that are not listed have no estimate: cost is stored as NULL rather than guessed.
"""

from typing import Any

PRICES_AS_OF = "2026-12-10"

# (input, output)
PRICES: dict[str, tuple[float, float]] = {
    "claude-fable-5-2": (8.00, 40.00),
    "claude-opus-5-6": (4.00, 20.00),
    "claude-opus-5-5": (4.00, 20.00),
    "claude-sonnet-5-6": (2.00, 10.00),
    "claude-sonnet-5-5": (2.00, 10.00),
    "claude-haiku-5-5": (0.10, 0.50),
    "claude-haiku-4-5": (1.00, 5.00),
    # Fictional prices for the built-in rule-based target, so cost features can be tried offline.
    "reference-small": (0.20, 0.80),
    "reference-large": (1.00, 4.00),
}


def resolve_price(model: str, overrides: dict[str, Any] | None = None) -> tuple[float, float] | None:
    override = (overrides or {}).get(model)
    if isinstance(override, dict) and "input" in override and "output" in override:
        return float(override["input"]), float(override["output"])
    return PRICES.get(model)


def estimate_cost(
    price: tuple[float, float] | list[float] | None, input_tokens: int, output_tokens: int
) -> float | None:
    if price is None:
        return None
    return (input_tokens * price[0] + output_tokens * price[1]) / 1_000_000
