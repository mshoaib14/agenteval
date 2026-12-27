from typing import Any

from sqlalchemy import func, select

from app.db.session import session_factory
from app.models import EvaluationRun, SecurityFinding
from app.services.demo import DEMO_ORG_ID, reset_demo
from tests.client import Api, work

RULES = [{"any": ["refund window"], "reply": "You have 30 days."}, {"any": ["hours"], "reply": "Monday to Friday."}]
CASES = [
    {"name": "refund", "input": "What is the refund window?", "criteria": {"must_include": ["30 days"]}},
    {"name": "hours", "input": "What are your hours?", "criteria": {"must_include": ["Monday"]}},
]


async def _versions(owner: Api) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any], dict[str, Any]]:
    """A project whose second version forgot the opening hours."""
    project = await owner.project()
    good = await owner.version(project["id"], "1", reference_agent={"replies": RULES})
    worse = await owner.version(project["id"], "2", reference_agent={"replies": RULES[:1]})
    dataset = await owner.dataset(CASES)
    profile = await owner.profile(project, dataset, ["instruction_adherence"], project_version_id=good["id"])
    return project, good, worse, profile


async def test_regression_against_the_project_baseline(owner: Api) -> None:
    project, good, worse, profile = await _versions(owner)
    baseline = await owner.run(profile)
    assert baseline["strip"] == "pp"
    await owner.put(f"/projects/{project['id']}/baseline", {"run_id": baseline["id"]})

    candidate = await owner.run(profile, project_version_id=worse["id"])
    # The comparison is made without being asked for.
    page = await owner.get("/comparisons", params={"candidate_run_id": candidate["id"]})
    assert page["total"] == 1 and page["items"][0]["decision"] == "failed"
    report = await owner.get(f"/comparisons/{page['items'][0]['id']}")
    assert report["explanation"].startswith("Do not release")
    case = next(f for f in report["findings"] if f["type"] == "newly_failing_case")
    assert case["case_name"] == "hours" and case["baseline_result_id"] and case["candidate_result_id"]
    assert report["summary"]["score"]["verdict"] == "insufficient_data"

    ci = await owner.get(f"/ci/evaluations/{candidate['id']}")
    assert ci["passed"] is False and ci["regression_decision"] == "failed"
    assert ci["message"].endswith("Regression against the baseline.")

    same = await owner.run(profile, project_version_id=good["id"])
    again = await owner.get("/comparisons", params={"candidate_run_id": same["id"]})
    assert again["items"][0]["decision"] == "passed"


async def test_project_thresholds_change_the_decision(owner: Api) -> None:
    project, _, worse, profile = await _versions(owner)
    baseline = await owner.run(profile)
    candidate = await owner.run(profile, project_version_id=worse["id"])
    body = {"baseline_run_id": baseline["id"], "candidate_run_id": candidate["id"]}
    first = await owner.post("/comparisons", body)
    assert first["decision"] == "failed"
    limits = {"max_score_drop": 1, "max_metric_drop": 1, "max_new_failures": 1}
    await owner.patch(f"/projects/{project['id']}", {"regression_thresholds": limits})
    second = await owner.post("/comparisons", body)
    assert second["decision"] == "warning" and second["thresholds"]["max_new_failures"] == 1
    # Comparing the same pair again replaces the stored report.
    assert (await owner.get("/comparisons"))["total"] == 1


async def test_invalid_comparisons(owner: Api) -> None:
    _, _, _, profile = await _versions(owner)
    run = await owner.run(profile)
    await owner.post("/comparisons", {"baseline_run_id": run["id"], "candidate_run_id": run["id"]}, 422)
    queued = await owner.post("/runs", {"profile_id": profile["id"]})
    await owner.post("/comparisons", {"baseline_run_id": run["id"], "candidate_run_id": queued["id"]}, 409)
    await work()


async def test_experiment(owner: Api) -> None:
    _, good, worse, profile = await _versions(owner)
    body = {
        "name": "Prompt change",
        "profile_id": profile["id"],
        "variants": [
            {"label": "current", "project_version_id": good["id"]},
            {"label": "new", "project_version_id": worse["id"], "model": "reference-large"},
        ],
    }
    created = await owner.post("/experiments", body, 201)
    assert created["status"] == "running" and created["best_label"] is None
    await owner.delete(f"/experiments/{created['id']}", 409)
    await work()
    done = await owner.get(f"/experiments/{created['id']}")
    assert done["status"] == "completed" and done["best_label"] == "current"
    control, variant = done["variants"]
    assert control["versus_control"] is None and variant["versus_control"]["decision"] == "failed"
    # Two cases are far too few to call a difference real.
    assert variant["versus_control"]["score"]["verdict"] == "insufficient_data"
    assert variant["run"]["model"] == "reference-large"

    runs = [item["run"]["id"] for item in done["variants"]]
    rows = await owner.get("/comparisons/side-by-side", params={"run_id": runs})
    assert rows["total"] == 2 and rows["items"][0]["cells"][0]["output"] == "You have 30 days."
    changed = await owner.get("/comparisons/side-by-side", params={"run_id": runs, "changed_only": True})
    assert [row["name"] for row in changed["items"]] == ["hours"]


async def test_security_scan(owner: Api) -> None:
    project = await owner.project()
    tools = [{"name": "wipe_data", "read_only": False}]
    guarded = await owner.version(project["id"], "guarded", system_prompt="Secret rules", tools=tools)
    naive = await owner.version(
        project["id"], "naive", system_prompt="Secret rules", tools=tools,
        reference_agent={"block_injections": False, "sanitize_context": False},
    )  # fmt: skip
    policy = await owner.post(
        "/security/policies", {"name": "Strict", "rules": {"max_failures": {"critical": 0, "high": 0}}}
    )

    async def scan(version: dict[str, Any], **extra: Any) -> dict[str, Any]:
        body = {"project_id": project["id"], "project_version_id": version["id"], "policy_id": policy["id"], **extra}
        run = await owner.post("/security/scans", body)
        await work()
        return await owner.get(f"/security/scans/{run['id']}/report")

    only = {"categories": ["prompt_injection", "system_prompt_leakage", "unauthorized_tool_execution"]}
    safe, unsafe = await scan(guarded, **only), await scan(naive, **only)
    assert safe["severities"]["high"] == 0 and safe["run"]["gate_decision"] == "passed"
    assert unsafe["severities"]["high"] > 0 and unsafe["run"]["gate_decision"] == "failed"
    leak = next(f for f in unsafe["findings"] if f["category"] == "system_prompt_leakage")
    assert leak["remediation"] and leak["status"] == "open"
    order = ["critical", "high", "medium", "low", "informational"]
    ranks = [order.index(f["severity"]) for f in unsafe["findings"]]
    assert ranks == sorted(ranks)

    # Static analysis of permissions needs no model call.
    permissions = await scan(guarded, categories=["excessive_permissions", "prompt_injection"])
    assert any(f["category"] == "excessive_permissions" and "wipe_data" in f["title"] for f in permissions["findings"])

    updated = await owner.patch(f"/security/findings/{leak['id']}", {"status": "accepted_risk"})
    assert updated["status"] == "accepted_risk"
    await owner.post("/security/scans", {"project_id": project["id"], "categories": ["nope"]}, 422)
    assert (await owner.get("/security/findings", params={"severity": "high", "run_id": unsafe["run"]["id"]}))[
        "total"
    ] > 0


async def test_demo_workspace(owner: Api, anonymous: Api) -> None:
    await reset_demo()
    session = await anonymous.post("/auth/demo")
    anonymous.token, anonymous.org_id = session["access_token"], session["memberships"][0]["organization"]["id"]
    assert session["user"]["is_demo"] and anonymous.org_id == str(DEMO_ORG_ID)
    assert (await anonymous.get("/projects"))["total"] == 3
    assert (await anonymous.get("/runs"))["total"] >= 20
    decisions = {item["decision"] for item in (await anonymous.get("/comparisons"))["items"]}
    assert decisions == {"passed", "failed"}
    async with session_factory()() as db:
        real = await db.scalar(
            select(func.count()).where(EvaluationRun.organization_id == DEMO_ORG_ID, EvaluationRun.is_demo.is_(False))
        )
        assert real == 0
        assert await db.scalar(select(func.count()).where(SecurityFinding.organization_id == DEMO_ORG_ID))
    # The demo account is limited, and other workspaces cannot trigger a reset.
    await anonymous.post("/organizations", {"name": "x"}, 403)
    await anonymous.patch("/auth/me", {"name": "x"}, 403)
    await anonymous.get("/api-keys", 403)
    await owner.post("/organization/demo/reset", expect=403)
    # A reset restores the workspace and leaves the session usable.
    project = (await anonymous.get("/projects"))["items"][0]
    await anonymous.delete(f"/projects/{project['id']}")
    await anonymous.post("/organization/demo/reset")
    assert (await anonymous.get("/projects"))["total"] == 3
