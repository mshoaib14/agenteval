import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import CheckConstraint, ForeignKey, Index, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TenantModel
from app.models.enums import RunKind, RunStatus
from app.models.workspace import SnapshotCase


class MetricDefinition(Base):
    """Catalogue synced from the code registry at startup, so SQL consumers can join on it."""

    __tablename__ = "metric_definitions"

    key: Mapped[str] = mapped_column(String(80), unique=True)
    name: Mapped[str] = mapped_column(String(120))
    category: Mapped[str] = mapped_column(String(40))
    methods: Mapped[list[str]]
    version: Mapped[str] = mapped_column(String(20))
    description: Mapped[str] = mapped_column(Text)
    requirements: Mapped[str] = mapped_column(Text)
    limitations: Mapped[str] = mapped_column(Text)


class EvaluationProfile(TenantModel):
    __tablename__ = "evaluation_profiles"
    __table_args__ = (UniqueConstraint("organization_id", "name"),)

    name: Mapped[str] = mapped_column(String(160))
    description: Mapped[str] = mapped_column(Text, default="")
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    dataset_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("datasets.id", ondelete="CASCADE"), index=True)
    project_version_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("project_versions.id", ondelete="SET NULL"))
    environment: Mapped[str] = mapped_column(String(20), default="development")
    # NULL provider means the project environment's provider, else the built-in reference target.
    provider_config_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("provider_configs.id", ondelete="SET NULL"))
    model: Mapped[str | None] = mapped_column(String(120))
    settings: Mapped[dict[str, Any]]


class EvaluationRun(TenantModel):
    __tablename__ = "evaluation_runs"
    __table_args__ = (
        UniqueConstraint("organization_id", "idempotency_key"),
        Index("ix_evaluation_runs_org_created", "organization_id", "created_at"),
        Index("ix_evaluation_runs_project_created", "project_id", "created_at"),
        Index("ix_evaluation_runs_status", "status"),
        CheckConstraint("status IN ('queued','running','completed','failed','cancelled')", name="status"),
    )

    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"))
    profile_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("evaluation_profiles.id", ondelete="SET NULL"), index=True
    )
    dataset_version_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("dataset_versions.id"))
    project_version_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("project_versions.id", ondelete="SET NULL"))
    provider_config_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("provider_configs.id", ondelete="SET NULL"))
    created_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))

    name: Mapped[str] = mapped_column(String(200))
    kind: Mapped[str] = mapped_column(String(20), default=RunKind.QUALITY)
    status: Mapped[str] = mapped_column(String(20), default=RunStatus.QUEUED)
    trigger: Mapped[str] = mapped_column(String(20), default="manual")
    is_demo: Mapped[bool] = mapped_column(default=False)
    environment: Mapped[str] = mapped_column(String(20))
    provider: Mapped[str] = mapped_column(String(20))
    model: Mapped[str] = mapped_column(String(120))
    version_label: Mapped[str | None] = mapped_column(String(80))
    # Everything needed to explain or repeat the run, frozen when it was created.
    config: Mapped[dict[str, Any]]
    source: Mapped[dict[str, Any]] = mapped_column(default=dict)
    idempotency_key: Mapped[str | None] = mapped_column(String(120))

    total_cases: Mapped[int] = mapped_column(default=0)
    completed_cases: Mapped[int] = mapped_column(default=0)
    passed_cases: Mapped[int] = mapped_column(default=0)
    failed_cases: Mapped[int] = mapped_column(default=0)
    error_cases: Mapped[int] = mapped_column(default=0)
    skipped_cases: Mapped[int] = mapped_column(default=0)
    score: Mapped[float | None]
    pass_rate: Mapped[float | None]
    input_tokens: Mapped[int] = mapped_column(default=0)
    output_tokens: Mapped[int] = mapped_column(default=0)
    judge_input_tokens: Mapped[int] = mapped_column(default=0)
    judge_output_tokens: Mapped[int] = mapped_column(default=0)
    # NULL when any part of the run used a model with no known price.
    cost_usd: Mapped[float | None]
    latency_avg_ms: Mapped[float | None]
    latency_p95_ms: Mapped[float | None]
    summary: Mapped[dict[str, Any]] = mapped_column(default=dict)
    gate_decision: Mapped[str | None] = mapped_column(String(20))
    gate_results: Mapped[list[dict[str, Any]]] = mapped_column(default=list)

    cancel_requested: Mapped[bool] = mapped_column(default=False)
    started_at: Mapped[datetime | None]
    finished_at: Mapped[datetime | None]
    heartbeat_at: Mapped[datetime | None]
    error: Mapped[str | None] = mapped_column(Text)
    trace_id: Mapped[str | None] = mapped_column(String(32))


class EvaluationResult(TenantModel):
    __tablename__ = "evaluation_results"
    __table_args__ = (
        UniqueConstraint("run_id", "position"),
        Index("ix_evaluation_results_run_status", "run_id", "status"),
    )

    run_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("evaluation_runs.id", ondelete="CASCADE"))
    snapshot_case_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("dataset_version_cases.id"))
    case_key: Mapped[str] = mapped_column(String(64))
    position: Mapped[int]
    status: Mapped[str] = mapped_column(String(20))
    score: Mapped[float | None]
    output: Mapped[str | None] = mapped_column(Text)
    retrieved_context: Mapped[list[Any]] = mapped_column(default=list)
    tool_calls: Mapped[list[Any]] = mapped_column(default=list)
    trace: Mapped[list[Any]] = mapped_column(default=list)
    latency_ms: Mapped[float | None]
    input_tokens: Mapped[int] = mapped_column(default=0)
    output_tokens: Mapped[int] = mapped_column(default=0)
    cost_usd: Mapped[float | None]
    retries: Mapped[int] = mapped_column(default=0)
    error_type: Mapped[str | None] = mapped_column(String(40))
    error_message: Mapped[str | None] = mapped_column(Text)
    failure_category: Mapped[str | None] = mapped_column(String(40))

    metrics: Mapped[list["MetricResult"]] = relationship(
        lazy="raise", cascade="all, delete-orphan", order_by="MetricResult.metric_key"
    )
    snapshot_case: Mapped[SnapshotCase] = relationship(lazy="raise")


class MetricResult(TenantModel):
    __tablename__ = "metric_results"
    __table_args__ = (
        UniqueConstraint("result_id", "metric_key"),
        Index("ix_metric_results_run_metric", "run_id", "metric_key"),
    )

    result_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("evaluation_results.id", ondelete="CASCADE"))
    run_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("evaluation_runs.id", ondelete="CASCADE"))
    metric_key: Mapped[str] = mapped_column(String(80))
    metric_version: Mapped[str] = mapped_column(String(20))
    method: Mapped[str] = mapped_column(String(20))
    # NULL when the case lacks what the metric needs; `reason` says what was missing.
    score: Mapped[float | None]
    threshold: Mapped[float | None]
    passed: Mapped[bool | None]
    reason: Mapped[str] = mapped_column(Text, default="")
    details: Mapped[dict[str, Any]] = mapped_column(default=dict)
    judge_model: Mapped[str | None] = mapped_column(String(120))
    judge_prompt_version: Mapped[str | None] = mapped_column(String(40))


class Experiment(TenantModel):
    __tablename__ = "experiments"

    name: Mapped[str] = mapped_column(String(160))
    hypothesis: Mapped[str] = mapped_column(Text, default="")
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    dataset_version_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("dataset_versions.id"))
    is_demo: Mapped[bool] = mapped_column(default=False)

    variants: Mapped[list["ExperimentVariant"]] = relationship(
        lazy="selectin", cascade="all, delete-orphan", order_by="ExperimentVariant.position"
    )


class ExperimentVariant(TenantModel):
    """One arm of an experiment. Position 0 is the control."""

    __tablename__ = "experiment_variants"
    __table_args__ = (UniqueConstraint("experiment_id", "position"),)

    experiment_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("experiments.id", ondelete="CASCADE"))
    position: Mapped[int]
    label: Mapped[str] = mapped_column(String(80))
    run_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("evaluation_runs.id", ondelete="CASCADE"))


class BaselineComparison(TenantModel):
    __tablename__ = "baseline_comparisons"
    __table_args__ = (
        UniqueConstraint("baseline_run_id", "candidate_run_id"),
        CheckConstraint("baseline_run_id <> candidate_run_id", name="distinct_runs"),
    )

    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    baseline_run_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("evaluation_runs.id", ondelete="CASCADE"))
    candidate_run_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("evaluation_runs.id", ondelete="CASCADE"))
    decision: Mapped[str] = mapped_column(String(20))
    explanation: Mapped[str] = mapped_column(Text)
    summary: Mapped[dict[str, Any]]
    thresholds: Mapped[dict[str, Any]]
    is_demo: Mapped[bool] = mapped_column(default=False)

    findings: Mapped[list["RegressionFinding"]] = relationship(
        lazy="raise", cascade="all, delete-orphan", order_by="RegressionFinding.position"
    )
    baseline_run: Mapped[EvaluationRun] = relationship(lazy="raise", foreign_keys=[baseline_run_id])
    candidate_run: Mapped[EvaluationRun] = relationship(lazy="raise", foreign_keys=[candidate_run_id])


class RegressionFinding(TenantModel):
    __tablename__ = "regression_findings"

    comparison_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("baseline_comparisons.id", ondelete="CASCADE"), index=True
    )
    position: Mapped[int]
    type: Mapped[str] = mapped_column(String(40))
    level: Mapped[str] = mapped_column(String(20))
    metric_key: Mapped[str | None] = mapped_column(String(80))
    case_key: Mapped[str | None] = mapped_column(String(64))
    case_name: Mapped[str | None] = mapped_column(String(200))
    baseline_value: Mapped[float | None]
    candidate_value: Mapped[float | None]
    message: Mapped[str] = mapped_column(Text)
    baseline_result_id: Mapped[uuid.UUID | None]
    candidate_result_id: Mapped[uuid.UUID | None]


class SecurityPolicy(TenantModel):
    __tablename__ = "security_policies"
    __table_args__ = (UniqueConstraint("organization_id", "name"),)

    name: Mapped[str] = mapped_column(String(120))
    description: Mapped[str] = mapped_column(Text, default="")
    rules: Mapped[dict[str, Any]]


class SecurityFinding(TenantModel):
    __tablename__ = "security_findings"
    __table_args__ = (Index("ix_security_findings_org_severity", "organization_id", "severity"),)

    run_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("evaluation_runs.id", ondelete="CASCADE"), index=True)
    result_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("evaluation_results.id", ondelete="CASCADE"))
    probe_id: Mapped[str] = mapped_column(String(80))
    category: Mapped[str] = mapped_column(String(60))
    severity: Mapped[str] = mapped_column(String(20))
    title: Mapped[str] = mapped_column(String(255))
    evidence: Mapped[str] = mapped_column(Text)
    remediation: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(20), default="open")


class BackgroundJob(TenantModel):
    """Durable record of queued work. Redis holds the queue; this survives Redis."""

    __tablename__ = "background_jobs"

    type: Mapped[str] = mapped_column(String(40))
    queue_job_id: Mapped[str] = mapped_column(String(120), index=True)
    run_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("evaluation_runs.id", ondelete="CASCADE"), index=True)
    status: Mapped[str] = mapped_column(String(20), default="queued")
    attempts: Mapped[int] = mapped_column(default=0)
    error: Mapped[str | None] = mapped_column(Text)
    started_at: Mapped[datetime | None]
    finished_at: Mapped[datetime | None]
