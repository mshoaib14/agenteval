"""Operational measures. Always recorded for a run, and used through release gates, not per-case scores."""

from app.evaluation.registry import MetricSpec, register

_DEFINITIONS = [
    ("latency", "Latency", "Time the target took to answer: mean and 95th percentile, in milliseconds. The attempt "
     "that produced the result is measured; earlier failed attempts are not.",
     "Wall-clock time from the worker, so it includes the network. The reference target's latency is simulated."),
    ("token_usage", "Token usage", "Input and output tokens reported by the provider.",
     "Zero when an HTTP target does not report usage. The reference target estimates four characters per token."),
    ("estimated_cost", "Estimated cost", "Tokens multiplied by the list price for the model, in USD.",
     "An estimate from a price table. Empty when the model has no known price. Judge usage is reported separately."),
    ("error_rate", "Error rate", "Share of cases that ended without a usable answer.",
     "Counts infrastructure failures as well as target failures."),
    ("retry_count", "Retry count", "Extra attempts made across the run.", "Retries inside an HTTP target are not visible."),
    ("timeout_rate", "Timeout rate", "Share of cases whose last attempt hit the timeout.",
     "Depends on the timeout chosen for the profile."),
]  # fmt: skip

for _key, _name, _description, _limitations in _DEFINITIONS:
    register(
        MetricSpec(
            key=_key,
            name=_name,
            category="operational",
            description=_description,
            requirements="None",
            limitations=_limitations,
            default_threshold=0.0,
            scope="run",
            score_range="Measured value in its own unit",
        )
    )
