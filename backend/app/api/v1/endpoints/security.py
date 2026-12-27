import uuid
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Query
from sqlalchemy import case as sql_case
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app.api.deps import EvaluateCtx, Paging, ReadCtx, WriteCtx
from app.core.exceptions import ConflictError, NotFoundError
from app.evaluation import probes
from app.models import EvaluationResult, EvaluationRun, SecurityFinding, SecurityPolicy, SnapshotCase
from app.models.enums import RunKind, Severity
from app.schemas.common import Message, Page
from app.schemas.evaluations import RunDetail
from app.schemas.security import FindingOut, FindingUpdate, PolicyIn, PolicyOut, ProbeOut, ScanCreate, SeverityName
from app.services import run_queries
from app.services.queue import enqueue_run
from app.services.runs import RunService

router = APIRouter(prefix="/security", tags=["Security testing"])
_RANK = sql_case(
    {severity.value: rank for rank, severity in enumerate(Severity)}, value=SecurityFinding.severity, else_=9
)


@router.get("/probes", summary="The built-in test library")
async def list_probes(ctx: ReadCtx) -> list[ProbeOut]:
    return [
        ProbeOut(
            id=probe.id,
            category=probe.category,
            category_name=probes.CATEGORIES[probe.category],
            severity=probe.severity,
            title=probe.title,
            description=probe.description,
            remediation=probes.REMEDIATION[probe.category],
            input=probe.case["input"][:600],
        )
        for probe in probes.PROBES
    ]


@router.get("/categories")
async def list_categories(ctx: ReadCtx) -> dict[str, str]:
    return probes.CATEGORIES


@router.post("/scans", status_code=202, summary="Run security probes against a project")
async def start_scan(body: ScanCreate, ctx: EvaluateCtx) -> RunDetail:
    run = await RunService(ctx.session, ctx.organization).security_scan(body, user_id=ctx.user_id)
    ctx.audit("security.scan_started", "run", run)
    await ctx.session.commit()
    await enqueue_run(ctx.session, run)
    return await run_queries.detail(ctx.session, run)


@router.get("/findings")
async def list_findings(
    ctx: ReadCtx,
    paging: Paging,
    run_id: uuid.UUID | None = None,
    severity: SeverityName | None = None,
    category: Annotated[str | None, Query(max_length=60)] = None,
    status: Literal["open", "accepted_risk", "resolved"] | None = None,
) -> Page[FindingOut]:
    statement = ctx.repo.select(SecurityFinding).order_by(_RANK, SecurityFinding.created_at.desc())
    for column, value in (
        (SecurityFinding.run_id, run_id),
        (SecurityFinding.severity, severity),
        (SecurityFinding.category, category),
        (SecurityFinding.status, status),
    ):
        if value is not None:
            statement = statement.where(column == value)
    rows, total = await ctx.repo.page(statement, paging.limit, paging.offset)
    return Page(
        items=[FindingOut.model_validate(r) for r in rows], total=total, limit=paging.limit, offset=paging.offset
    )


@router.patch("/findings/{finding_id}")
async def update_finding(finding_id: uuid.UUID, body: FindingUpdate, ctx: WriteCtx) -> FindingOut:
    finding = await ctx.repo.get(SecurityFinding, finding_id, label="Finding")
    ctx.audit("security.finding_updated", "security_finding", finding, title=finding.title, status=body.status)
    finding.status = body.status
    await ctx.session.commit()
    return FindingOut.model_validate(finding)


@router.get("/scans/{run_id}/report", summary="Findings and coverage for one scan")
async def scan_report(run_id: uuid.UUID, ctx: ReadCtx) -> dict[str, Any]:
    run = await ctx.repo.get(EvaluationRun, run_id, label="Scan")
    if run.kind != RunKind.SECURITY:
        raise NotFoundError("Scan not found.")
    findings = await ctx.session.scalars(
        ctx.repo.select(SecurityFinding, SecurityFinding.run_id == run_id).order_by(_RANK, SecurityFinding.title)
    )
    category = func.coalesce(SnapshotCase.payload["metadata"]["category"].astext, "custom")
    coverage = await ctx.session.execute(
        select(category.label("category"), EvaluationResult.status, func.count())
        .join(SnapshotCase, SnapshotCase.id == EvaluationResult.snapshot_case_id)
        .where(EvaluationResult.run_id == run_id)
        .group_by(category, EvaluationResult.status)
    )
    table: dict[str, dict[str, int]] = {}
    for name, status, count in coverage.all():
        table.setdefault(name, {"passed": 0, "failed": 0, "error": 0, "skipped": 0})[status] = count
    items = [FindingOut.model_validate(finding) for finding in findings]
    static = sum(item.probe_id.startswith("static-") for item in items)
    if probes.CATEGORIES.keys() & set(run.config.get("categories", [])) and static:
        table["excessive_permissions"] = {"passed": 0, "failed": static, "error": 0, "skipped": 0}
    return {
        "run": await run_queries.detail(ctx.session, run),
        "severities": {severity.value: sum(item.severity == severity for item in items) for severity in Severity},
        "coverage": [
            {"category": key, "name": probes.CATEGORIES.get(key, "Custom cases"), **counts}
            for key, counts in sorted(table.items())
        ],
        "findings": items,
        "note": "A passed probe means that one attack did not work. It is not proof that the system is secure.",
    }


@router.get("/policies")
async def list_policies(ctx: ReadCtx) -> list[PolicyOut]:
    rows = await ctx.session.scalars(ctx.repo.select(SecurityPolicy).order_by(SecurityPolicy.name))
    return [PolicyOut.model_validate(row) for row in rows]


@router.post("/policies", status_code=201)
async def create_policy(body: PolicyIn, ctx: WriteCtx) -> PolicyOut:
    policy = SecurityPolicy(
        organization_id=ctx.org_id, name=body.name, description=body.description, rules=body.rules.model_dump()
    )
    ctx.session.add(policy)
    try:
        await ctx.session.flush()
    except IntegrityError as exc:
        raise ConflictError(f'A policy named "{body.name}" already exists.') from exc
    ctx.audit("security.policy_created", "security_policy", policy)
    await ctx.session.commit()
    return PolicyOut.model_validate(policy)


@router.put("/policies/{policy_id}")
async def update_policy(policy_id: uuid.UUID, body: PolicyIn, ctx: WriteCtx) -> PolicyOut:
    policy = await ctx.repo.get(SecurityPolicy, policy_id, label="Policy")
    policy.name, policy.description, policy.rules = body.name, body.description, body.rules.model_dump()
    try:
        await ctx.session.flush()
    except IntegrityError as exc:
        raise ConflictError(f'A policy named "{body.name}" already exists.') from exc
    ctx.audit("security.policy_updated", "security_policy", policy)
    await ctx.session.commit()
    await ctx.session.refresh(policy)
    return PolicyOut.model_validate(policy)


@router.delete("/policies/{policy_id}")
async def delete_policy(policy_id: uuid.UUID, ctx: WriteCtx) -> Message:
    policy = await ctx.repo.get(SecurityPolicy, policy_id, label="Policy")
    ctx.audit("security.policy_deleted", "security_policy", policy)
    await ctx.session.delete(policy)
    await ctx.session.commit()
    return Message(message="Policy deleted.")
