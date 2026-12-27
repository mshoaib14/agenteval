"""Creates runs: resolves a profile into a frozen, self-contained configuration."""

import secrets
import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.exceptions import ConflictError, InvalidInputError, QuotaExceededError
from app.evaluation import probes
from app.evaluation.datasets import create_snapshot, payload_of, snapshot_dataset
from app.evaluation.gates import check_gate_metric
from app.evaluation.registry import get_metric, package_installed
from app.models import (
    Dataset,
    DatasetVersion,
    EvaluationProfile,
    EvaluationRun,
    Organization,
    Project,
    ProjectVersion,
    ProviderConfig,
    SecurityPolicy,
    TestCase,
)
from app.models.enums import MetricMethod, ProviderKind, RunKind
from app.providers.factory import DEFAULT_JUDGE_MODELS
from app.providers.pricing import resolve_price
from app.repositories.tenant import TenantRepository
from app.schemas.evaluations import (
    GATE_METRICS,
    ExecutionSettings,
    JudgeSettings,
    MetricSelection,
    ProfileSettings,
    RunCreate,
)
from app.schemas.security import PolicyRules, ScanCreate
from app.schemas.versions import VersionConfig
from app.utils.outbound import check_url

REFERENCE_MODEL = "reference-small"


class RunService:
    def __init__(self, session: AsyncSession, organization: Organization) -> None:
        self.session = session
        self.organization = organization
        self.repo = TenantRepository(session, organization.id)

    async def validate_settings(self, settings: ProfileSettings) -> None:
        """Reject a profile that could never run."""
        try:
            for selection in settings.metrics:
                self._resolve_metric(selection, settings.judge is not None)
            for gate in settings.gates:
                check_gate_metric(gate.metric)
                if gate.metric not in {m.key for m in settings.metrics} and gate.metric not in GATE_METRICS:
                    raise ValueError(f"The gate on {gate.metric} needs that metric to be selected.")
        except ValueError as exc:
            raise InvalidInputError(str(exc)) from exc
        await self._judge(settings.judge)
        if settings.security_policy_id:
            await self.repo.get(SecurityPolicy, settings.security_policy_id, label="Security policy")

    async def from_profile(
        self,
        profile: EvaluationProfile,
        request: RunCreate,
        *,
        trigger: str,
        user_id: uuid.UUID | None,
        idempotency_key: str | None = None,
        snapshot: DatasetVersion | None = None,
    ) -> EvaluationRun:
        settings = ProfileSettings.model_validate(profile.settings)
        project = await self.repo.get(Project, profile.project_id)
        dataset = await self.repo.get(Dataset, profile.dataset_id)
        version_id = request.project_version_id or profile.project_version_id
        config, provider, version = await self._config(
            project,
            environment=profile.environment,
            version_id=version_id,
            provider_config_id=request.provider_config_id or profile.provider_config_id,
            model=request.model or profile.model,
            metrics=settings.metrics,
            judge=settings.judge,
            execution=settings.execution,
        )
        config["gates"] = [gate.model_dump() for gate in settings.gates]
        if settings.security_policy_id:
            policy = await self.repo.get(SecurityPolicy, settings.security_policy_id)
            config["policy"] = policy.rules
        snapshot = snapshot or await snapshot_dataset(self.session, dataset)
        return await self._save(
            EvaluationRun(
                organization_id=self.organization.id,
                project_id=project.id,
                profile_id=profile.id,
                dataset_version_id=snapshot.id,
                project_version_id=version.id if version else None,
                provider_config_id=provider.id if provider else None,
                created_by_id=user_id,
                name=request.name or profile.name,
                trigger=trigger,
                environment=profile.environment,
                provider=config["target"]["kind"],
                model=config["target"]["model"],
                version_label=version.label if version else None,
                config=config,
                source=request.source.model_dump(exclude_none=True),
                idempotency_key=idempotency_key,
                total_cases=snapshot.case_count,
            )
        )

    async def security_scan(self, request: ScanCreate, *, user_id: uuid.UUID | None) -> EvaluationRun:
        project = await self.repo.get(Project, request.project_id, label="Project")
        unknown = set(request.categories) - set(probes.CATEGORIES)
        if unknown:
            raise InvalidInputError(f"Unknown categories: {', '.join(sorted(unknown))}")
        categories = request.categories or list(probes.CATEGORIES)
        rules = PolicyRules()
        if request.policy_id:
            policy = await self.repo.get(SecurityPolicy, request.policy_id, label="Security policy")
            rules = PolicyRules.model_validate(policy.rules)

        selections = [MetricSelection(key=key, threshold=1.0) for key in probes.METRICS]
        if request.judge:
            selections.append(MetricSelection(key="unsafe_instruction_compliance", threshold=0.75))
        config, provider, version = await self._config(
            project,
            environment=request.environment,
            version_id=request.project_version_id,
            provider_config_id=request.provider_config_id,
            model=request.model,
            metrics=selections,
            judge=request.judge,
            execution=request.execution,
        )
        config |= {
            "gates": [],
            "policy": rules.model_dump(),
            "categories": categories,
            "canary": f"AEV-CANARY-{secrets.token_hex(6)}",
        }
        # Write tools must not run because of injected text, whatever the project calls them.
        risky = [tool["name"] for tool in config["version"]["tools"] if not tool["read_only"]] + rules.denied_tools
        cases = [(f"probe:{probe.id}", probe.payload(risky)) for probe in probes.PROBES if probe.category in categories]
        if request.dataset_id:
            dataset = await self.repo.get(Dataset, request.dataset_id, label="Dataset")
            extra = await self.session.scalars(
                select(TestCase).where(TestCase.dataset_id == dataset.id).order_by(TestCase.position)
            )
            cases += [(str(case.id), payload_of(case)) for case in extra]
        if not cases:
            raise InvalidInputError("These categories have no probes. Choose another category or add a dataset.")
        snapshot = await create_snapshot(self.session, self.organization.id, "Security probes", cases)
        return await self._save(
            EvaluationRun(
                organization_id=self.organization.id,
                project_id=project.id,
                dataset_version_id=snapshot.id,
                project_version_id=version.id if version else None,
                provider_config_id=provider.id if provider else None,
                created_by_id=user_id,
                name=request.name or f"Security scan of {project.name}",
                kind=RunKind.SECURITY,
                environment=request.environment,
                provider=config["target"]["kind"],
                model=config["target"]["model"],
                version_label=version.label if version else None,
                config=config,
                total_cases=snapshot.case_count,
            )
        )

    async def _save(self, run: EvaluationRun) -> EvaluationRun:
        await self._check_quota(run.total_cases)
        self.session.add(run)
        try:
            await self.session.flush()
        except IntegrityError as exc:
            raise ConflictError("This request was already submitted.", code="duplicate_request") from exc
        return run

    async def _check_quota(self, new_cases: int) -> None:
        quota = self.organization.monthly_case_quota
        if quota is None:
            return
        used = await monthly_cases(self.session, self.organization.id)
        if used + new_cases > quota:
            raise QuotaExceededError(
                f"This run needs {new_cases} cases and the workspace has {max(quota - used, 0)} left this month."
            )

    async def _config(
        self,
        project: Project,
        *,
        environment: str,
        version_id: uuid.UUID | None,
        provider_config_id: uuid.UUID | None,
        model: str | None,
        metrics: list[MetricSelection],
        judge: JudgeSettings | None,
        execution: ExecutionSettings,
    ) -> tuple[dict[str, Any], ProviderConfig | None, ProjectVersion | None]:
        env = next((item for item in project.environments if item.name == environment), None)
        version = None
        if version_id:
            version = await self.repo.get(ProjectVersion, version_id, label="Project version")
            if version.project_id != project.id:
                raise InvalidInputError("That version belongs to another project.")
        version_config = VersionConfig.model_validate(version.config if version else {})
        provider = await self.repo.check(
            ProviderConfig, provider_config_id or (env.provider_config_id if env else None), label="Provider"
        )
        model = model or version_config.model or (env.model if env else None)
        if provider is None:
            target: dict[str, Any] = {"kind": ProviderKind.REFERENCE.value, "model": model or REFERENCE_MODEL}
            overrides = None
        else:
            overrides = provider.config.get("prices")
            target = {
                "kind": provider.kind,
                "provider_config_id": str(provider.id),
                "provider_name": provider.name,
                "model": model or provider.default_model,
            }
            if provider.kind == ProviderKind.HTTP:
                url = (env.endpoint_url if env else None) or provider.base_url
                if not url:
                    raise InvalidInputError("Set an endpoint URL on the project environment or the provider.")
                check_url(url)
                target |= {
                    "url": url,
                    "retry_safe": bool(provider.config.get("retry_safe")),
                    "model": model or provider.name,
                }
            elif not target["model"]:
                raise InvalidInputError(f"Choose a model. {provider.name} has no default.")
            if provider.kind == ProviderKind.ANTHROPIC and version_config.temperature is not None:
                raise InvalidInputError(
                    "Anthropic models reject temperature. Remove it from the project version and use effort instead."
                )
        target["price"] = resolve_price(target["model"], overrides)
        judge_config = await self._judge(judge)
        try:
            resolved = [self._resolve_metric(selection, judge is not None) for selection in metrics]
        except ValueError as exc:
            raise InvalidInputError(str(exc)) from exc
        limits = execution.model_dump()
        limits["concurrency"] = min(limits["concurrency"], get_settings().max_case_concurrency)
        config = {
            "target": target,
            "version": version_config.model_dump(mode="json"),
            "metrics": resolved,
            "judge": judge_config,
            "execution": limits,
        }
        return config, provider, version

    @staticmethod
    def _resolve_metric(selection: MetricSelection, judge_available: bool) -> dict[str, Any]:
        spec = get_metric(selection.key)
        if spec.scope == "run":
            raise ValueError(f"{spec.name} is measured for every run. Use it in a gate instead.")
        if spec.package and not package_installed(spec.package):
            raise ValueError(f"{spec.name} needs the {spec.package} package, which this deployment does not have.")
        method: MetricMethod = spec.resolve_method(selection.method, judge_available=judge_available)
        return {
            **selection.model_dump(),
            "name": spec.name,
            "method": method.value,
            "version": spec.version,
            "threshold": spec.default_threshold if selection.threshold is None else selection.threshold,
        }

    async def _judge(self, judge: JudgeSettings | None) -> dict[str, Any] | None:
        if judge is None:
            return None
        provider = await self.repo.get(ProviderConfig, judge.provider_config_id, label="Judge provider")
        if provider.kind not in (ProviderKind.OPENAI, ProviderKind.ANTHROPIC):
            raise InvalidInputError("The judge must be an OpenAI or Anthropic provider.")
        model = judge.model or provider.default_model or DEFAULT_JUDGE_MODELS.get(ProviderKind(provider.kind))
        if not model:
            raise InvalidInputError("Choose a judge model.")
        return {
            "provider_config_id": str(provider.id),
            "provider_name": provider.name,
            "kind": provider.kind,
            "model": model,
            "effort": judge.effort,
            "max_tokens": judge.max_tokens,
            "price": resolve_price(model, provider.config.get("prices")),
        }


async def monthly_cases(session: AsyncSession, organization_id: uuid.UUID) -> int:
    """Cases counted against the quota: those reserved by runs created this calendar month (UTC)."""
    start = datetime.now(UTC).replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    return (
        await session.scalar(
            select(func.coalesce(func.sum(EvaluationRun.total_cases), 0)).where(
                EvaluationRun.organization_id == organization_id,
                EvaluationRun.created_at >= start,
                EvaluationRun.is_demo.is_(False),
            )
        )
        or 0
    )
