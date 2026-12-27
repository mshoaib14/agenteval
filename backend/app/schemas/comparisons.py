import uuid
from datetime import datetime
from typing import Any

from app.schemas.common import Out, Schema
from app.schemas.evaluations import RunSummary


class ComparisonIn(Schema):
    baseline_run_id: uuid.UUID
    candidate_run_id: uuid.UUID


class RegressionFindingOut(Out):
    id: uuid.UUID
    type: str
    level: str
    metric_key: str | None
    case_key: str | None
    case_name: str | None
    baseline_value: float | None
    candidate_value: float | None
    message: str
    baseline_result_id: uuid.UUID | None
    candidate_result_id: uuid.UUID | None


class ComparisonListItem(Out):
    id: uuid.UUID
    project_id: uuid.UUID
    project_name: str
    decision: str
    explanation: str
    is_demo: bool
    created_at: datetime
    baseline_run: RunSummary
    candidate_run: RunSummary
    finding_count: int


class ComparisonOut(ComparisonListItem):
    summary: dict[str, Any]
    thresholds: dict[str, Any]
    findings: list[RegressionFindingOut]


class VariantOut(Out):
    id: uuid.UUID
    position: int
    label: str
    run: RunSummary
    metrics: list[dict[str, Any]]
    # Paired comparison with the control, once both runs have completed.
    versus_control: dict[str, Any] | None = None


class ExperimentListItem(Out):
    id: uuid.UUID
    name: str
    hypothesis: str
    project_id: uuid.UUID
    is_demo: bool
    created_at: datetime
    status: str
    variant_labels: list[str]
    best_label: str | None


class ExperimentOut(ExperimentListItem):
    dataset_name: str
    dataset_version_number: int
    case_count: int
    variants: list[VariantOut]


class SideBySideCell(Out):
    result_id: uuid.UUID | None
    status: str | None
    score: float | None
    output: str | None
    latency_ms: float | None


class SideBySideRow(Out):
    case_key: str
    name: str
    input: str
    expected: str | None
    cells: list[SideBySideCell]
