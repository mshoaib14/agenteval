import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import Field, field_validator

from app.evaluation.regression import RegressionThresholds
from app.schemas.cases import CasePayload
from app.schemas.common import Description, Environment, LongName, Name, Out, Schema, Tags
from app.schemas.versions import VersionConfig

ProjectTypeName = Literal["llm_app", "rag_app", "agent", "multi_agent", "mcp_app", "custom"]
DatasetCategory = Literal["general", "rag", "tool_calling", "structured_output", "support", "mcp", "security"]


class EnvironmentIn(Schema):
    name: Environment
    endpoint_url: str | None = Field(default=None, max_length=2048)
    provider_config_id: uuid.UUID | None = None
    model: str | None = Field(default=None, max_length=120)

    @field_validator("endpoint_url", "model")
    @classmethod
    def _blank_is_none(cls, value: str | None) -> str | None:
        return value or None


class EnvironmentOut(Out):
    id: uuid.UUID
    name: str
    endpoint_url: str | None
    provider_config_id: uuid.UUID | None
    model: str | None


class ProjectIn(Schema):
    name: Name
    description: Description = ""
    type: ProjectTypeName
    tags: Tags = Field(default_factory=list)


class ProjectUpdate(Schema):
    name: Name | None = None
    description: Description | None = None
    type: ProjectTypeName | None = None
    tags: Tags | None = None
    regression_thresholds: RegressionThresholds | None = None


class BaselineUpdate(Schema):
    run_id: uuid.UUID | None


class ProjectOut(Out):
    id: uuid.UUID
    name: str
    description: str
    type: str
    tags: list[str]
    baseline_run_id: uuid.UUID | None
    regression_thresholds: RegressionThresholds
    environments: list[EnvironmentOut]
    created_at: datetime
    updated_at: datetime


class ProjectListItem(ProjectOut):
    run_count: int = 0
    dataset_count: int = 0
    last_run_at: datetime | None = None
    last_score: float | None = None
    last_pass_rate: float | None = None


class VersionIn(Schema):
    label: str = Field(min_length=1, max_length=80)
    notes: Description = ""
    config: VersionConfig = Field(default_factory=VersionConfig)


class VersionOut(Out):
    id: uuid.UUID
    project_id: uuid.UUID
    label: str
    notes: str
    config: VersionConfig
    created_at: datetime


class DatasetIn(Schema):
    name: LongName
    description: Description = ""
    project_id: uuid.UUID | None = None
    category: DatasetCategory = "general"
    tags: Tags = Field(default_factory=list)


class DatasetUpdate(Schema):
    name: LongName | None = None
    description: Description | None = None
    project_id: uuid.UUID | None = None
    category: DatasetCategory | None = None
    tags: Tags | None = None


class DatasetOut(Out):
    id: uuid.UUID
    name: str
    description: str
    project_id: uuid.UUID | None
    category: str
    tags: list[str]
    case_count: int = 0
    created_at: datetime
    updated_at: datetime


class DatasetVersionOut(Out):
    id: uuid.UUID
    dataset_id: uuid.UUID | None
    dataset_name: str
    number: int
    content_hash: str
    case_count: int
    created_at: datetime


class CaseOut(CasePayload):
    id: uuid.UUID
    position: int
    updated_at: datetime


class ImportIssue(Out):
    location: str
    message: str


class ImportReport(Out):
    valid: int
    issues: list[ImportIssue]
    warnings: list[str] = Field(default_factory=list)
    preview: list[CasePayload]
    imported: int = 0


class ExampleDataset(Out):
    key: str
    name: str
    description: str
    category: str
    case_count: int


class ExampleImport(Schema):
    key: str
    project_id: uuid.UUID | None = None


class ExperimentVariantIn(Schema):
    label: str = Field(min_length=1, max_length=80)
    profile_id: uuid.UUID | None = None
    project_version_id: uuid.UUID | None = None
    provider_config_id: uuid.UUID | None = None
    model: str | None = Field(default=None, max_length=120)


class ExperimentIn(Schema):
    name: LongName
    hypothesis: Description = ""
    profile_id: uuid.UUID
    variants: list[ExperimentVariantIn] = Field(min_length=2, max_length=6)


JsonDict = dict[str, Any]
