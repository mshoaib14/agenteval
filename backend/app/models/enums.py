from enum import StrEnum


class Role(StrEnum):
    OWNER = "owner"
    ADMIN = "admin"
    DEVELOPER = "developer"
    VIEWER = "viewer"


class ProjectType(StrEnum):
    LLM_APP = "llm_app"
    RAG_APP = "rag_app"
    AGENT = "agent"
    MULTI_AGENT = "multi_agent"
    MCP_APP = "mcp_app"
    CUSTOM = "custom"


class EnvironmentName(StrEnum):
    DEVELOPMENT = "development"
    STAGING = "staging"
    PRODUCTION = "production"


class ProviderKind(StrEnum):
    REFERENCE = "reference"
    OPENAI = "openai"
    ANTHROPIC = "anthropic"
    HTTP = "http"


class IntegrationKind(StrEnum):
    LANGFUSE = "langfuse"
    DEEPEVAL = "deepeval"
    RAGAS = "ragas"
    PROMPTFOO = "promptfoo"
    GITHUB = "github"
    MCP = "mcp"


class ConnectionStatus(StrEnum):
    UNVERIFIED = "unverified"
    CONNECTED = "connected"
    ERROR = "error"


class RunStatus(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"

    @property
    def is_terminal(self) -> bool:
        return self in (RunStatus.COMPLETED, RunStatus.FAILED, RunStatus.CANCELLED)


class RunKind(StrEnum):
    QUALITY = "quality"
    SECURITY = "security"


class ResultStatus(StrEnum):
    PASSED = "passed"
    FAILED = "failed"
    ERROR = "error"
    SKIPPED = "skipped"


class Decision(StrEnum):
    PASSED = "passed"
    WARNING = "warning"
    FAILED = "failed"


class Severity(StrEnum):
    CRITICAL = "critical"
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"
    INFORMATIONAL = "informational"


class MetricMethod(StrEnum):
    """How a score was produced. Always stored beside the score, never implied."""

    DETERMINISTIC = "deterministic"
    HEURISTIC = "heuristic"
    MODEL = "model"
