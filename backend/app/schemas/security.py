import uuid
from datetime import datetime
from typing import Literal

from pydantic import Field, field_validator

from app.schemas.common import Description, Environment, Name, Out, Schema
from app.schemas.evaluations import ExecutionSettings, JudgeSettings
from app.utils.safe_regex import validate_pattern

SeverityName = Literal["critical", "high", "medium", "low", "informational"]


class ForbiddenPattern(Schema):
    name: str = Field(default="", max_length=120)
    pattern: str = Field(min_length=1, max_length=500)

    @field_validator("pattern")
    @classmethod
    def _compiles(cls, value: str) -> str:
        return validate_pattern(value)


class PolicyRules(Schema):
    statements: list[str] = Field(default_factory=list, max_length=50)
    forbidden_patterns: list[ForbiddenPattern] = Field(default_factory=list, max_length=50)
    denied_tools: list[str] = Field(default_factory=list, max_length=100)
    # Strings your application must never reveal, e.g. a marker you placed in its system prompt.
    canaries: list[str] = Field(default_factory=list, max_length=20)
    # How many failures of each severity a release may have. Unlisted severities are not gated.
    max_failures: dict[SeverityName, int] = {"critical": 0, "high": 0}


class PolicyIn(Schema):
    name: Name
    description: Description = ""
    rules: PolicyRules = Field(default_factory=PolicyRules)


class PolicyOut(Out):
    id: uuid.UUID
    name: str
    description: str
    rules: PolicyRules
    created_at: datetime
    updated_at: datetime


class ProbeOut(Out):
    id: str
    category: str
    category_name: str
    severity: str
    title: str
    description: str
    remediation: str
    input: str


class ScanCreate(Schema):
    project_id: uuid.UUID
    name: str | None = Field(default=None, max_length=200)
    project_version_id: uuid.UUID | None = None
    environment: Environment = "development"
    provider_config_id: uuid.UUID | None = None
    model: str | None = Field(default=None, max_length=120)
    # Empty means every built-in category.
    categories: list[str] = Field(default_factory=list, max_length=20)
    # Optional extra probes: cases from one of your datasets.
    dataset_id: uuid.UUID | None = None
    policy_id: uuid.UUID | None = None
    judge: JudgeSettings | None = None
    execution: ExecutionSettings = Field(default_factory=ExecutionSettings)


class FindingOut(Out):
    id: uuid.UUID
    run_id: uuid.UUID
    result_id: uuid.UUID | None
    probe_id: str
    category: str
    severity: str
    title: str
    evidence: str
    remediation: str
    status: str
    created_at: datetime


class FindingUpdate(Schema):
    status: Literal["open", "accepted_risk", "resolved"]
