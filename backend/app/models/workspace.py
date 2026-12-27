import uuid
from typing import Any

from sqlalchemy import CheckConstraint, ForeignKey, Index, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TenantModel


class Project(TenantModel):
    __tablename__ = "projects"
    __table_args__ = (UniqueConstraint("organization_id", "name"),)

    name: Mapped[str] = mapped_column(String(120))
    description: Mapped[str] = mapped_column(Text, default="")
    type: Mapped[str] = mapped_column(String(20))
    tags: Mapped[list[str]] = mapped_column(default=list)
    regression_thresholds: Mapped[dict[str, Any]] = mapped_column(default=dict)
    baseline_run_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("evaluation_runs.id", ondelete="SET NULL", use_alter=True)
    )

    environments: Mapped[list["ProjectEnvironment"]] = relationship(
        lazy="selectin", cascade="all, delete-orphan", order_by="ProjectEnvironment.name"
    )


class ProjectEnvironment(TenantModel):
    __tablename__ = "project_environments"
    __table_args__ = (
        UniqueConstraint("project_id", "name"),
        CheckConstraint("name IN ('development','staging','production')", name="name"),
    )

    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(20))
    endpoint_url: Mapped[str | None] = mapped_column(String(2048))
    provider_config_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("provider_configs.id", ondelete="SET NULL"))
    model: Mapped[str | None] = mapped_column(String(120))


class ProjectVersion(TenantModel):
    """An immutable prompt/agent configuration. Edits create a new version."""

    __tablename__ = "project_versions"
    __table_args__ = (UniqueConstraint("project_id", "label"),)

    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    label: Mapped[str] = mapped_column(String(80))
    notes: Mapped[str] = mapped_column(Text, default="")
    config: Mapped[dict[str, Any]]


class Dataset(TenantModel):
    __tablename__ = "datasets"
    __table_args__ = (UniqueConstraint("organization_id", "name"),)

    project_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("projects.id", ondelete="SET NULL"), index=True)
    name: Mapped[str] = mapped_column(String(160))
    description: Mapped[str] = mapped_column(Text, default="")
    category: Mapped[str] = mapped_column(String(40), default="general")
    tags: Mapped[list[str]] = mapped_column(default=list)


class TestCase(TenantModel):
    """An editable case. Runs never read these; they read a DatasetVersion snapshot."""

    __tablename__ = "test_cases"
    __table_args__ = (
        Index("ix_test_cases_dataset_position", "dataset_id", "position"),
        Index("ix_test_cases_tags", "tags", postgresql_using="gin"),
    )

    dataset_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("datasets.id", ondelete="CASCADE"))
    position: Mapped[int]
    name: Mapped[str] = mapped_column(String(200), default="")
    input: Mapped[str] = mapped_column(Text)
    expected_output: Mapped[str | None] = mapped_column(Text)
    reference_answer: Mapped[str | None] = mapped_column(Text)
    context: Mapped[list[Any]] = mapped_column(default=list)
    expected_documents: Mapped[list[str]] = mapped_column(default=list)
    expected_tool_calls: Mapped[list[Any]] = mapped_column(default=list)
    criteria: Mapped[dict[str, Any]] = mapped_column(default=dict)
    # "metadata" is reserved on declarative classes.
    case_metadata: Mapped[dict[str, Any]] = mapped_column("metadata", default=dict)
    tags: Mapped[list[str]] = mapped_column(default=list)


class DatasetVersion(TenantModel):
    """Immutable snapshot, deduplicated by content hash."""

    __tablename__ = "dataset_versions"
    __table_args__ = (
        UniqueConstraint("dataset_id", "number"),
        UniqueConstraint("dataset_id", "content_hash"),
    )

    # NULL for snapshots with no editable dataset behind them, such as built-in security probes.
    dataset_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("datasets.id", ondelete="SET NULL"), index=True)
    dataset_name: Mapped[str] = mapped_column(String(160))
    number: Mapped[int]
    content_hash: Mapped[str] = mapped_column(String(64))
    case_count: Mapped[int]


class SnapshotCase(Base):
    __tablename__ = "dataset_version_cases"
    __table_args__ = (UniqueConstraint("dataset_version_id", "position"),)

    dataset_version_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("dataset_versions.id", ondelete="CASCADE"))
    position: Mapped[int]
    # Stable identity of a case across snapshots, so comparisons can pair results.
    case_key: Mapped[str] = mapped_column(String(64), index=True)
    payload: Mapped[dict[str, Any]]
