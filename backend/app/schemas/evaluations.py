"""Evaluation profiles, runs and results."""

import uuid
from datetime import datetime
from typing import Annotated, Any, Literal

from pydantic import Field, field_validator

from app.schemas.common import Description, Environment, LongName, Out, Schema

GATE_METRICS = {
    "score": "Overall score",
    "pass_rate": "Pass rate",
    "error_rate": "Error rate",
    "timeout_rate": "Timeout rate",
    "retry_count": "Retry count",
    "latency_avg_ms": "Average latency (ms)",
    "latency_p95_ms": "P95 latency (ms)",
    "total_tokens": "Total tokens",
    "cost_usd": "Estimated cost (USD)",
    "critical_security_failures": "Critical security failures",
    "high_security_failures": "High security failures",
}


class MetricSelection(Schema):
    key: str = Field(max_length=80)
    method: Literal["auto", "deterministic", "heuristic", "model"] = "auto"
    threshold: float | None = Field(default=None, ge=0, le=1)
    weight: float = Field(default=1.0, gt=0, le=100)
    # Non-required metrics are reported but do not decide whether a case passes.
    required: bool = True
    params: dict[str, str | int | float | bool] = Field(default_factory=dict)


class Gate(Schema):
    """A release condition on the whole run. `metric` is a metric key or one of GATE_METRICS."""

    metric: str = Field(max_length=80)
    operator: Literal[">=", "<=", "=="]
    value: float
    # A failed blocking gate fails the release; a failed non-blocking gate is a warning.
    blocking: bool = True


class JudgeSettings(Schema):
    provider_config_id: uuid.UUID
    model: str | None = Field(default=None, max_length=120)
    effort: Literal["low", "medium", "high", "xhigh", "max"] | None = None
    max_tokens: int = Field(default=4096, ge=256, le=32_000)


class ExecutionSettings(Schema):
    concurrency: int = Field(default=4, ge=1, le=50)
    timeout_seconds: float = Field(default=60, ge=1, le=600)
    max_retries: int = Field(default=2, ge=0, le=5)
    backoff_seconds: float = Field(default=1.0, ge=0, le=30)


class ProfileSettings(Schema):
    metrics: list[MetricSelection] = Field(min_length=1, max_length=40)
    gates: list[Gate] = Field(default_factory=list, max_length=40)
    judge: JudgeSettings | None = None
    execution: ExecutionSettings = Field(default_factory=ExecutionSettings)
    security_policy_id: uuid.UUID | None = None

    @field_validator("metrics")
    @classmethod
    def _unique(cls, value: list[MetricSelection]) -> list[MetricSelection]:
        keys = [metric.key for metric in value]
        if len(keys) != len(set(keys)):
            raise ValueError("Each metric can be selected once")
        return value


class ProfileIn(Schema):
    name: LongName
    description: Description = ""
    project_id: uuid.UUID
    dataset_id: uuid.UUID
    project_version_id: uuid.UUID | None = None
    environment: Environment = "development"
    provider_config_id: uuid.UUID | None = None
    model: str | None = Field(default=None, max_length=120)
    settings: ProfileSettings


class ProfileOut(Out):
    id: uuid.UUID
    name: str
    description: str
    project_id: uuid.UUID
    dataset_id: uuid.UUID
    project_version_id: uuid.UUID | None
    environment: str
    provider_config_id: uuid.UUID | None
    model: str | None
    settings: ProfileSettings
    created_at: datetime
    updated_at: datetime


class RunSource(Schema):
    """Where a run came from, for CI."""

    repository: str | None = Field(default=None, max_length=200, pattern=r"^[\w.-]+/[\w.-]+$")
    commit_sha: str | None = Field(default=None, max_length=64, pattern=r"^[0-9a-fA-F]{7,64}$")
    branch: str | None = Field(default=None, max_length=255)
    pull_request: int | None = Field(default=None, ge=1)
    build_url: str | None = Field(default=None, max_length=2048, pattern=r"^https://")


class RunCreate(Schema):
    profile_id: uuid.UUID
    name: str | None = Field(default=None, max_length=200)
    # Per-run overrides, used by experiments and one-off comparisons.
    project_version_id: uuid.UUID | None = None
    provider_config_id: uuid.UUID | None = None
    model: str | None = Field(default=None, max_length=120)
    source: RunSource = Field(default_factory=RunSource)


class RunSummary(Out):
    id: uuid.UUID
    name: str
    project_id: uuid.UUID
    profile_id: uuid.UUID | None
    kind: str
    status: str
    trigger: str
    is_demo: bool
    environment: str
    provider: str
    model: str
    version_label: str | None
    total_cases: int
    completed_cases: int
    passed_cases: int
    failed_cases: int
    error_cases: int
    skipped_cases: int
    score: float | None
    pass_rate: float | None
    input_tokens: int
    output_tokens: int
    cost_usd: float | None
    latency_avg_ms: float | None
    latency_p95_ms: float | None
    gate_decision: str | None
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None
    # One character per case in order: p passed, f failed, e error, s skipped, "." pending.
    strip: str = ""


class RunDetail(RunSummary):
    dataset_version_id: uuid.UUID
    dataset_name: str
    dataset_version_number: int
    project_version_id: uuid.UUID | None
    config: dict[str, Any]
    source: dict[str, Any]
    summary: dict[str, Any]
    gate_results: list[dict[str, Any]]
    judge_input_tokens: int
    judge_output_tokens: int
    cancel_requested: bool
    error: str | None
    trace_id: str | None


class MetricResultOut(Out):
    metric_key: str
    metric_version: str
    method: str
    score: float | None
    threshold: float | None
    passed: bool | None
    reason: str
    details: dict[str, Any]
    judge_model: str | None
    judge_prompt_version: str | None


class ResultRow(Out):
    id: uuid.UUID
    position: int
    case_key: str
    case_name: str
    input: str
    status: str
    score: float | None
    output: str | None
    latency_ms: float | None
    input_tokens: int
    output_tokens: int
    cost_usd: float | None
    retries: int
    error_type: str | None
    failure_category: str | None


class ResultDetail(ResultRow):
    run_id: uuid.UUID
    case: dict[str, Any]
    retrieved_context: list[Any]
    tool_calls: list[Any]
    trace: list[Any]
    error_message: str | None
    metrics: list[MetricResultOut]
    previous_id: uuid.UUID | None
    next_id: uuid.UUID | None


class MetricInfo(Out):
    key: str
    name: str
    category: str
    scope: str
    methods: list[str]
    description: str
    requirements: str
    limitations: str
    score_range: str
    default_threshold: float
    version: str
    available: bool
    unavailable_reason: str | None = None


ResultStatusFilter = Annotated[Literal["passed", "failed", "error", "skipped"] | None, Field()]
