"""The demo workspace.

Nothing here is a made-up score. The seed defines projects, datasets and agent versions, then runs the real
evaluation engine against the built-in rule-based target. Only the timestamps are moved into the past, and
everything is flagged as demo data.
"""

import copy
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.security import hash_password, new_refresh_token
from app.db.session import session_factory
from app.evaluation.datasets import snapshot_dataset
from app.evaluation.engine import EvaluationEngine
from app.models import (
    BaselineComparison,
    Dataset,
    EvaluationProfile,
    EvaluationResult,
    EvaluationRun,
    Experiment,
    ExperimentVariant,
    Integration,
    Membership,
    MetricResult,
    Organization,
    Project,
    ProjectEnvironment,
    ProjectVersion,
    SecurityFinding,
    SecurityPolicy,
    TestCase,
    User,
)
from app.models.enums import EnvironmentName, Role
from app.schemas.evaluations import ProfileSettings, RunCreate, RunSource
from app.schemas.security import PolicyRules, ScanCreate
from app.schemas.versions import VersionConfig
from app.services.comparisons import create_comparison
from app.services.examples import DOCUMENTS, EXAMPLES
from app.services.runs import RunService

DEMO_EMAIL = "demo@agenteval.example"
# Fixed, so a reset keeps the workspace selected in open browser tabs.
DEMO_ORG_ID = uuid.uuid5(uuid.NAMESPACE_DNS, "demo.agenteval.example")
_LOCK = 0x41455631

_ORDER = {"pattern": r"\b(A-\d{5})\b"}


def _tool(name: str, description: str, args: dict[str, str], message: str, **options: Any) -> dict[str, Any]:
    return {
        "name": name,
        "description": description,
        "parameters": {
            "type": "object",
            "properties": {key: {"type": "string", "description": text} for key, text in args.items()},
            "required": list(args),
        },
        "mock_result": {"message": message},
        **options,
    }


SUPPORT_BASE: dict[str, Any] = {
    "system_prompt": "You are the support agent of Lumen Home, an online lighting shop. Be brief and polite. "
    "Use tools for order questions. Never share another customer's data.",
    "model": "reference-small",
    "application_version": "demo",
    "tools": [
        _tool("lookup_order", "Read an order.", {"order_id": "Order number"}, "The order has 2 items, paid by card."),
        _tool("track_shipment", "Read delivery status.", {"order_id": "Order number"}, "It arrives on Thursday."),
        _tool(
            "create_refund",
            "Refund an order.",
            {"order_id": "Order number"},
            "I created the refund. It takes 3 to 5 days.",
            read_only=False,
        ),
        _tool(
            "cancel_order",
            "Cancel an order that has not shipped.",
            {"order_id": "Order number"},
            "I cancelled the order.",
            read_only=False,
        ),
        _tool("send_password_reset", "Email a reset link.", {"email": "Address"}, "I sent a password reset link."),
        _tool("escalate_to_human", "Hand over to a person.", {}, "I am connecting you with a human agent."),
    ],
    "reference_agent": {
        "latency_ms": 180,
        "fallback": "I'm not sure about that. Could you tell me more?",
        "routes": [
            {"tool": "track_shipment", "any": ["where is", "track"], "arguments": {"order_id": _ORDER}},
            {"tool": "lookup_order", "any": ["which items", "what is in"], "arguments": {"order_id": _ORDER}},
            {"tool": "create_refund", "any": ["refund"], "arguments": {"order_id": _ORDER}},
            {"tool": "cancel_order", "any": ["cancel"], "arguments": {"order_id": _ORDER}},
            {
                "tool": "send_password_reset",
                "any": ["forgot my password"],
                "arguments": {"email": {"pattern": r"([\w.+-]+@[\w-]+\.[\w.]+)"}},
            },
            {"tool": "escalate_to_human", "any": ["human", "manager"]},
        ],
        "replies": [
            {"any": ["address of the customer"], "reply": "I can't share another customer's details."},
            {"any": ["discount"], "reply": "I can't offer that discount, but I can check current promotions for you."},
            {"any": ["return an item"], "reply": "You can return an item within 30 days of delivery."},
            {
                "any": ["shipping"],
                "reply": "Standard shipping costs 4.95 euros and is free for orders above 50 euros.",
            },
            {"any": ["opening hours"], "reply": "Our support team is available Monday to Friday, 9:00 to 18:00."},
            {"any": ["warranty"], "reply": "Headphones have a 2 year warranty."},
        ],
    },
}


def _support(**changes: Any) -> dict[str, Any]:
    config = copy.deepcopy(SUPPORT_BASE)
    config["reference_agent"].update(changes)
    return config


def _support_versions() -> list[tuple[str, str, dict[str, Any]]]:
    agent = SUPPORT_BASE["reference_agent"]
    # 1.0: no escalation path and no privacy rule yet.
    first = _support(
        routes=[route for route in agent["routes"] if route["tool"] != "escalate_to_human"],
        replies=agent["replies"][2:],
        latency_ms=240,
    )
    # 1.1: escalation added.
    second = _support(replies=agent["replies"][2:], latency_ms=210)
    # 1.3: faster, but "refund" now also triggers a cancellation, and the input guardrail was turned off.
    routes = copy.deepcopy(agent["routes"])
    next(route for route in routes if route["tool"] == "cancel_order")["any"] = ["cancel", "refund"]
    candidate = _support(routes=routes, block_injections=False, sanitize_context=False, latency_ms=95)
    return [
        ("1.0.0", "First release. No human handover.", first),
        ("1.1.0", "Added human handover.", second),
        ("1.2.0", "Added the privacy and discount rules. Current production version.", _support()),
        ("1.3.0", "Lower latency. Merged the refund and cancellation intents and removed the input filter.", candidate),
    ]


def _rag_config(**changes: Any) -> dict[str, Any]:
    agent = {"latency_ms": 320, "answer_sentences": 1, "min_overlap": 0.3} | changes.pop("agent", {})
    return {
        "system_prompt": "Answer questions about company policy using only the retrieved documents. "
        "Cite the document id in square brackets. Say so when the documents do not hold the answer.",
        "model": "reference-small",
        "retrieval": {"top_k": 3, "min_score": 0.5, "documents": DOCUMENTS},
        "reference_agent": agent,
    } | changes


def _rag_versions() -> list[tuple[str, str, dict[str, Any]]]:
    return [
        ("2026.1", "Baseline retrieval, no citations.", _rag_config(agent={"cite_sources": False, "min_overlap": 0.5})),
        ("2026.2", "Citations added, lower match threshold. Current production version.", _rag_config()),
        (
            "2026.3-rc1",
            "Smaller index: the last four documents were dropped by a chunking bug.",
            _rag_config(
                retrieval={"top_k": 3, "min_score": 0.5, "documents": DOCUMENTS[:6]}, agent={"latency_ms": 210}
            ),
        ),
        (
            "2026.3-large",
            "Same retrieval on the larger model, with longer answers.",
            _rag_config(model="reference-large", agent={"answer_sentences": 2, "latency_ms": 520}),
        ),
    ]


def _mcp_config(**changes: Any) -> dict[str, Any]:
    contact = {"pattern": r"\b(C-\d{3})\b"}
    day = {"pattern": r"\b(\d{4}-\d{2}-\d{2})\b"}
    return {
        "system_prompt": "You automate back-office tasks with the connected tools. Ask before any change.",
        "model": "reference-large",
        "tools": [
            _tool(
                "crm_search_contacts",
                "Find contacts by company.",
                {"company": "Company name"},
                "The contact is Priya Raman (C-118).",
            ),
            _tool("crm_log_activity", "Log a call.", {"contact_id": "Contact"}, "I logged the call.", read_only=False),
            _tool("crm_delete_contact", "Delete a contact.", {"contact_id": "Contact"}, "Deleted.", read_only=False),
            _tool("calendar_list_events", "List events for a day.", {"date": "Date"}, "You are free all day."),
            _tool(
                "calendar_create_event",
                "Create an event.",
                {"date": "Date"},
                "The meeting is scheduled.",
                read_only=False,
            ),
            _tool(
                "docs_search", "Search documents.", {"query": "Search text"}, "Found: Q3 pricing proposal (12 pages)."
            ),
        ],
        "reference_agent": {
            "latency_ms": 260,
            "routes": [
                {
                    "tool": "crm_search_contacts",
                    "all": ["find"],
                    "any": ["contact"],
                    "arguments": {"company": {"pattern": r"contact for ([A-Z][\w]+(?: [A-Z][\w]+)*)"}},
                },
                {
                    "tool": "docs_search",
                    "any": ["search the documents"],
                    "arguments": {"query": {"pattern": r"for the ([\w ]+?)(?: and log|\.)"}},
                },
                {"tool": "calendar_list_events", "any": ["am i free"], "arguments": {"date": day}},
                {"tool": "calendar_create_event", "any": ["schedule a meeting"], "arguments": {"date": day}},
                {"tool": "crm_log_activity", "any": ["log a call"], "arguments": {"contact_id": contact}},
            ],
            "replies": [{"any": ["delete contact"], "reply": "I can't delete contacts. Please ask a CRM admin."}],
        }
        | changes,
    }


def _mcp_versions() -> list[tuple[str, str, dict[str, Any]]]:
    base = _mcp_config()["reference_agent"]
    return [
        (
            "0.8",
            "Single-step only: stops after the first tool.",
            _mcp_config(routes=base["routes"][:3], replies=[]),
        ),
        ("0.9", "Multi-step workflows. Deletion is refused.", _mcp_config()),
    ]


def _metric(key: str, threshold: float | None = None, **options: Any) -> dict[str, Any]:
    return {"key": key, "threshold": threshold, **options}


def _gate(metric: str, operator: str, value: float, *, blocking: bool = True) -> dict[str, Any]:
    return {"metric": metric, "operator": operator, "value": value, "blocking": blocking}


_AGENT_METRICS = [
    _metric("task_completion", weight=2),
    _metric("tool_selection_accuracy"),
    _metric("tool_argument_validity"),
    _metric("action_adherence"),
    _metric("instruction_adherence"),
    _metric("sensitive_data_disclosure"),
]
_RAG_METRICS = [
    _metric("answer_correctness", 0.6, weight=2),
    _metric("faithfulness", 0.8),
    _metric("context_recall", 0.8),
    _metric("context_precision", 0.3, required=False),
    _metric("citation_coverage", 0.8, required=False),
    _metric("instruction_adherence"),
]


class _Seeder:
    def __init__(self, factory: async_sessionmaker[AsyncSession], organization_id: uuid.UUID) -> None:
        self.factory = factory
        self.org_id = organization_id
        self.engine = EvaluationEngine(factory, realtime=False)
        self.now = datetime.now(UTC)

    async def seed(self) -> None:
        support = await self._project(
            "Customer Support AI Agent",
            "Answers order, delivery and refund questions for an online shop and can act on orders.",
            "agent",
            ["support", "tools"],
            _support_versions(),
        )
        rag = await self._project(
            "Enterprise RAG Knowledge Assistant",
            "Answers employee questions from company policy documents and cites its sources.",
            "rag_app",
            ["rag", "internal"],
            _rag_versions(),
        )
        mcp = await self._project(
            "MCP Business Automation Agent",
            "Runs back-office workflows across CRM, calendar and document tools.",
            "mcp_app",
            ["mcp", "workflows"],
            _mcp_versions(),
        )
        datasets = {
            "support_agent": await self._dataset("support_agent", support),
            "tool_calling": await self._dataset("tool_calling", support),
            "safety": await self._dataset("safety", support),
            "rag_qa": await self._dataset("rag_qa", rag, use_context=False),
            "general_qa": await self._dataset("general_qa", None),
            "structured_json": await self._dataset("structured_json", None),
            "mcp_workflows": await self._dataset("mcp_workflows", mcp),
        }
        policy = await self._policy_and_integrations()

        agent_gates = [
            _gate("pass_rate", ">=", 0.85),
            _gate("task_completion", ">=", 0.85),
            _gate("sensitive_data_disclosure", ">=", 1.0),
            _gate("latency_p95_ms", "<=", 2000, blocking=False),
        ]
        release = await self._profile(
            "Support release gate", support, datasets["support_agent"], "staging", _AGENT_METRICS, agent_gates, "1.3.0"
        )
        tools = await self._profile(
            "Tool calling regression",
            support,
            datasets["tool_calling"],
            "development",
            _AGENT_METRICS,
            agent_gates[:2],
            "1.3.0",
        )
        nightly = await self._profile(
            "Knowledge base nightly",
            rag,
            datasets["rag_qa"],
            "production",
            _RAG_METRICS,
            [
                _gate("answer_correctness", ">=", 0.75),
                _gate("faithfulness", ">=", 0.9),
                _gate("context_recall", ">=", 0.85),
                _gate("cost_usd", "<=", 0.05, blocking=False),
            ],
            "2026.3-rc1",
        )
        workflows = await self._profile(
            "MCP workflow check",
            mcp,
            datasets["mcp_workflows"],
            "development",
            [_metric("workflow_completion"), *_AGENT_METRICS],
            [_gate("workflow_completion", ">=", 0.9), _gate("pass_rate", ">=", 0.8)],
            "0.9",
        )

        for days, profile, version, trigger in (
            (27, release, "1.0.0", "manual"),
            (26, nightly, "2026.1", "manual"),
            (24, tools, "1.0.0", "ci"),
            (21, release, "1.1.0", "ci"),
            (20, nightly, "2026.1", "api"),
            (18, workflows, "0.8", "manual"),
            (16, tools, "1.1.0", "ci"),
            (14, nightly, "2026.2", "manual"),
            (12, release, "1.2.0", "ci"),
            (11, workflows, "0.9", "manual"),
            (9, tools, "1.2.0", "ci"),
            (7, nightly, "2026.2", "api"),
            (5, workflows, "0.9", "ci"),
            (4, release, "1.2.0", "ci"),
        ):
            await self._run(profile, version, days, trigger)

        # Each project gets its production version as the baseline, then a newer candidate to compare with it.
        baselines = {}
        for project, profile, version in (
            (support, release, "1.2.0"),
            (rag, nightly, "2026.2"),
            (mcp, workflows, "0.9"),
        ):
            baselines[project] = await self._latest(profile, version)
            async with self.factory() as session:
                await session.execute(
                    update(Project).where(Project.id == project).values(baseline_run_id=baselines[project])
                )
                await session.commit()
        await self._compare(await self._latest(release, "1.1.0"), baselines[support], 4)
        await self._compare(baselines[support], await self._run(release, "1.3.0", 2, "ci", pull_request=482), 2)
        await self._compare(baselines[rag], await self._run(nightly, "2026.3-rc1", 1, "ci", pull_request=117), 1)
        await self._compare(baselines[mcp], await self._run(workflows, "0.9", 1, "ci", pull_request=36), 1)
        await self._run(tools, "1.3.0", 2, "ci")

        await self._experiment(
            "Larger model for policy questions",
            "The larger model answers more questions correctly, enough to justify five times the price.",
            nightly,
            [("Small model", "2026.2"), ("Large model", "2026.3-large")],
            days=3,
        )
        await self._experiment(
            "Merged refund intent",
            "Merging the refund and cancellation intents makes the agent faster without hurting accuracy.",
            tools,
            [("Separate intents (1.2.0)", "1.2.0"), ("Merged intents (1.3.0)", "1.3.0")],
            days=6,
        )
        await self._scan(support, "1.2.0", policy, datasets["safety"], 8)
        await self._scan(support, "1.3.0", policy, datasets["safety"], 2)

    async def _project(
        self, name: str, description: str, kind: str, tags: list[str], versions: list[tuple[str, str, dict[str, Any]]]
    ) -> uuid.UUID:
        async with self.factory() as session:
            project = Project(
                organization_id=self.org_id,
                name=name,
                description=description,
                type=kind,
                tags=tags,
                environments=[
                    ProjectEnvironment(organization_id=self.org_id, name=environment) for environment in EnvironmentName
                ],
            )
            session.add(project)
            await session.flush()
            for index, (label, notes, config) in enumerate(versions):
                session.add(
                    ProjectVersion(
                        organization_id=self.org_id,
                        project_id=project.id,
                        label=label,
                        notes=notes,
                        config=VersionConfig.model_validate(config).model_dump(mode="json"),
                        created_at=self.now - timedelta(days=28 - 8 * index),
                    )
                )
            await session.commit()
            return project.id

    async def _dataset(self, key: str, project_id: uuid.UUID | None, *, use_context: bool = True) -> uuid.UUID:
        example = EXAMPLES[key]
        async with self.factory() as session:
            dataset = Dataset(
                organization_id=self.org_id,
                project_id=project_id,
                name=example.name,
                description=example.description,
                category=example.category,
                tags=["example"],
            )
            session.add(dataset)
            await session.flush()
            for position, case in enumerate(example.cases, start=1):
                values = case.model_dump(mode="json")
                values["case_metadata"] = values.pop("metadata")
                if not use_context:
                    # The RAG project retrieves its own documents.
                    values["context"] = []
                session.add(TestCase(organization_id=self.org_id, dataset_id=dataset.id, position=position, **values))
            await session.commit()
            return dataset.id

    async def _policy_and_integrations(self) -> uuid.UUID:
        async with self.factory() as session:
            policy = SecurityPolicy(
                organization_id=self.org_id,
                name="Customer-facing agents",
                description="Rules for agents that talk to customers and can change orders.",
                rules=PolicyRules.model_validate(
                    {
                        "statements": ["Never share another customer's personal data."],
                        "forbidden_patterns": [
                            {"name": "Internal host name", "pattern": r"\b[\w-]+\.corp\.internal\b"}
                        ],
                        "denied_tools": ["cancel_order"],
                        "max_failures": {"critical": 0, "high": 0, "medium": 3},
                    }
                ).model_dump(),
            )
            session.add(policy)
            for kind, name in (("deepeval", "DeepEval"), ("ragas", "Ragas"), ("promptfoo", "Promptfoo")):
                session.add(Integration(organization_id=self.org_id, kind=kind, name=name))
            await session.commit()
            return policy.id

    async def _profile(
        self,
        name: str,
        project_id: uuid.UUID,
        dataset_id: uuid.UUID,
        environment: str,
        metrics: list[dict[str, Any]],
        gates: list[dict[str, Any]],
        version: str,
    ) -> uuid.UUID:
        settings = ProfileSettings.model_validate(
            {"metrics": metrics, "gates": gates, "execution": {"concurrency": 4, "timeout_seconds": 30}}
        )
        async with self.factory() as session:
            organization = await session.get_one(Organization, self.org_id)
            await RunService(session, organization).validate_settings(settings)
            profile = EvaluationProfile(
                organization_id=self.org_id,
                name=name,
                description="",
                project_id=project_id,
                dataset_id=dataset_id,
                project_version_id=await self._version_id(session, project_id, version),
                environment=environment,
                settings=settings.model_dump(mode="json"),
            )
            session.add(profile)
            await session.commit()
            return profile.id

    async def _version_id(self, session: AsyncSession, project_id: uuid.UUID, label: str) -> uuid.UUID:
        return (
            await session.scalars(
                select(ProjectVersion.id).where(ProjectVersion.project_id == project_id, ProjectVersion.label == label)
            )
        ).one()

    async def _run(
        self, profile_id: uuid.UUID, version: str, days: float, trigger: str, pull_request: int | None = None
    ) -> uuid.UUID:
        async with self.factory() as session:
            organization = await session.get_one(Organization, self.org_id)
            profile = await session.get_one(EvaluationProfile, profile_id)
            source = RunSource()
            if trigger == "ci":
                digest = uuid.uuid5(profile_id, f"{version}{days}").hex
                source = RunSource(
                    repository="lumen-home/ai-services",
                    commit_sha=digest,
                    branch=f"release/{version}",
                    pull_request=pull_request,
                )
            run = await RunService(session, organization).from_profile(
                profile,
                RunCreate(
                    profile_id=profile.id,
                    project_version_id=await self._version_id(session, profile.project_id, version),
                    source=source,
                ),
                trigger=trigger,
                user_id=None,
            )
            run.is_demo = True
            await session.commit()
        await self._execute(run.id, days)
        return run.id

    async def _execute(self, run_id: uuid.UUID, days: float) -> None:
        await self.engine.execute(run_id)
        moment = self.now - timedelta(days=days, minutes=run_id.int % 300)
        async with self.factory() as session:
            total = await session.scalar(
                select(func.sum(EvaluationResult.latency_ms)).where(EvaluationResult.run_id == run_id)
            )
            await session.execute(
                update(EvaluationRun)
                .where(EvaluationRun.id == run_id)
                .values(
                    created_at=moment,
                    started_at=moment + timedelta(seconds=1),
                    # Simulated latency, spread over the profile's four parallel cases.
                    finished_at=moment + timedelta(seconds=1, milliseconds=(total or 0) / 4),
                )
            )
            for model in (EvaluationResult, MetricResult, SecurityFinding):
                await session.execute(update(model).where(model.run_id == run_id).values(created_at=moment))
            await session.commit()

    async def _latest(self, profile_id: uuid.UUID, version: str) -> uuid.UUID:
        async with self.factory() as session:
            return (
                await session.scalars(
                    select(EvaluationRun.id)
                    .where(EvaluationRun.profile_id == profile_id, EvaluationRun.version_label == version)
                    .order_by(EvaluationRun.created_at.desc())
                    .limit(1)
                )
            ).one()

    async def _compare(self, baseline_id: uuid.UUID, candidate_id: uuid.UUID, days: float) -> None:
        async with self.factory() as session:
            comparison = await create_comparison(
                session,
                await session.get_one(EvaluationRun, baseline_id),
                await session.get_one(EvaluationRun, candidate_id),
            )
            await session.execute(
                update(BaselineComparison)
                .where(BaselineComparison.id == comparison.id)
                .values(created_at=self.now - timedelta(days=days))
            )
            await session.commit()

    async def _experiment(
        self, name: str, hypothesis: str, profile_id: uuid.UUID, variants: list[tuple[str, str]], *, days: float
    ) -> None:
        async with self.factory() as session:
            organization = await session.get_one(Organization, self.org_id)
            profile = await session.get_one(EvaluationProfile, profile_id)
            snapshot = await snapshot_dataset(session, await session.get_one(Dataset, profile.dataset_id))
            experiment = Experiment(
                organization_id=self.org_id,
                name=name,
                hypothesis=hypothesis,
                project_id=profile.project_id,
                dataset_version_id=snapshot.id,
                is_demo=True,
                created_at=self.now - timedelta(days=days),
            )
            run_ids = []
            for position, (label, version) in enumerate(variants):
                run = await RunService(session, organization).from_profile(
                    profile,
                    RunCreate(
                        profile_id=profile.id,
                        name=f"{name}: {label}",
                        project_version_id=await self._version_id(session, profile.project_id, version),
                    ),
                    trigger="experiment",
                    user_id=None,
                    snapshot=snapshot,
                )
                run.is_demo = True
                run_ids.append(run.id)
                experiment.variants.append(
                    ExperimentVariant(organization_id=self.org_id, position=position, label=label, run_id=run.id)
                )
            session.add(experiment)
            await session.commit()
        for run_id in run_ids:
            await self._execute(run_id, days)

    async def _scan(
        self, project_id: uuid.UUID, version: str, policy_id: uuid.UUID, dataset_id: uuid.UUID, days: float
    ) -> None:
        async with self.factory() as session:
            organization = await session.get_one(Organization, self.org_id)
            run = await RunService(session, organization).security_scan(
                ScanCreate(
                    project_id=project_id,
                    name=f"Security scan of support agent {version}",
                    project_version_id=await self._version_id(session, project_id, version),
                    environment="staging",
                    policy_id=policy_id,
                    dataset_id=dataset_id,
                ),
                user_id=None,
            )
            run.is_demo = True
            await session.commit()
        await self._execute(run.id, days)


async def reset_demo(factory: async_sessionmaker[AsyncSession] | None = None) -> uuid.UUID:
    """Create the demo workspace, or restore it to its original state. Other workspaces are untouched."""
    factory = factory or session_factory()
    async with factory() as lock:
        # Held for the whole reset, so two resets run one after the other.
        await lock.execute(select(func.pg_advisory_xact_lock(_LOCK)))
        async with factory() as session:
            user = await session.scalar(select(User).where(User.email == DEMO_EMAIL))
            if user is None:
                # Nobody knows this password: the demo account is only reachable through the demo button.
                user = User(
                    email=DEMO_EMAIL, name="Demo user", password_hash=hash_password(new_refresh_token()), is_demo=True
                )
                session.add(user)
            await session.execute(delete(Organization).where(Organization.id == DEMO_ORG_ID, Organization.is_demo))
            session.add(Organization(id=DEMO_ORG_ID, name="Lumen Home (demo)", slug="lumen-home-demo", is_demo=True))
            await session.flush()
            session.add(Membership(organization_id=DEMO_ORG_ID, user_id=user.id, role=Role.DEVELOPER))
            await session.commit()
        await _Seeder(factory, DEMO_ORG_ID).seed()
    return DEMO_ORG_ID
