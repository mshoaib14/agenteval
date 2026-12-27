"""Roles, API key scopes and tenant isolation."""

import uuid
from typing import Any

import pytest

from tests.client import Api


@pytest.mark.parametrize(
    ("role", "read", "write", "admin"),
    [("viewer", 200, 403, 403), ("developer", 200, 201, 403), ("admin", 200, 201, 200)],
)
async def test_roles(owner: Api, role: str, read: int, write: int, admin: int) -> None:
    member = await owner.member(role)
    await member.get("/projects", read)
    await member.post("/projects", {"name": role, "type": "agent"}, write)
    await member.get("/api-keys", admin)
    await member.delete("/organization", 403, params={"confirm": "Acme"})


@pytest.mark.parametrize(("scopes", "evaluate", "write"), [(["read"], 403, 403), (["read", "write"], 403, 201)])
async def test_api_key_scopes(owner: Api, scopes: list[str], evaluate: int, write: int) -> None:
    key = await owner.with_key(*scopes)
    await key.get("/projects", 200)
    await key.post("/runs", {"profile_id": str(uuid.uuid4())}, evaluate)
    await key.post("/projects", {"name": "By key", "type": "agent"}, write)
    # No key can administer the organization or act as a user.
    await key.get("/api-keys", 403)
    await key.post("/invitations", {"email": "x@example.com", "role": "admin"}, 403)
    await key.get("/auth/me", 403)


async def test_api_key_lifecycle(owner: Api) -> None:
    created = await owner.post("/api-keys", {"name": "CI", "scopes": ["read"]})
    assert created["key"].startswith("aev_")
    listed = await owner.get("/api-keys")
    assert created["key"] not in str(listed)
    key = Api(owner.http, token=created["key"])
    await key.get("/runs")
    assert (await owner.get("/api-keys"))[0]["last_used_at"]
    await owner.delete(f"/api-keys/{created['id']}")
    await key.get("/runs", 401)


async def test_last_owner_is_protected(owner: Api) -> None:
    me = (await owner.get("/members"))[0]
    await owner.patch(f"/members/{me['id']}", {"role": "viewer"}, 409)
    await owner.delete(f"/members/{me['id']}", 409)
    admin = await owner.member("admin")
    # An admin cannot remove an owner or promote anyone to owner.
    await admin.delete(f"/members/{me['id']}", 403)
    mine = next(m for m in await admin.get("/members") if m["role"] == "admin")
    await admin.patch(f"/members/{mine['id']}", {"role": "owner"}, 403)


async def test_not_a_member(owner: Api, other_owner: Api) -> None:
    other_owner.org_id = owner.org_id
    assert (await other_owner.get("/projects", 403))["error"]["code"] == "not_a_member"
    key = await owner.with_key("read")
    key.org_id = str(uuid.uuid4())
    await key.get("/projects", 403)


async def _everything(api: Api) -> dict[str, str]:
    """One of each resource, by path."""
    project = await api.project()
    version = await api.version(project["id"], "1")
    dataset = await api.dataset([{"input": "What?", "expected_output": "That", "context": ["That"]}])
    case = (await api.get(f"/datasets/{dataset['id']}/cases"))["items"][0]
    profile = await api.profile(project, dataset, ["exact_match"])
    run = await api.run(profile)
    second = await api.run(profile)
    comparison = await api.post("/comparisons", {"baseline_run_id": run["id"], "candidate_run_id": second["id"]})
    result = (await api.get(f"/runs/{run['id']}/results"))["items"][0]
    experiment = await api.post(
        "/experiments", {"name": "E", "profile_id": profile["id"], "variants": [{"label": "a"}, {"label": "b"}]}
    )
    provider = await api.post("/providers", {"name": "P", "kind": "openai", "secret": "sk-test-000"})
    integration = await api.post("/integrations", {"name": "R", "kind": "ragas"})
    # The host must never resolve: a reachable one would be called, and its retries would hold up the queue.
    webhook = await api.post("/webhooks", {"name": "W", "url": "https://hooks.invalid/x", "events": ["run.completed"]})
    policy = await api.post("/security/policies", {"name": "Policy"})
    return {
        "project_id": project["id"],
        "version_id": version["id"],
        "dataset_id": dataset["id"],
        "case_id": case["id"],
        "profile_id": profile["id"],
        "run_id": run["id"],
        "result_id": result["id"],
        "comparison_id": comparison["id"],
        "experiment_id": experiment["id"],
        "provider_id": provider["id"],
        "integration_id": integration["id"],
        "webhook_id": webhook["id"],
        "policy_id": policy["id"],
        "name": "staging",
        "finding_id": str(uuid.uuid4()),
        "invitation_id": str(uuid.uuid4()),
        "member_id": (await api.get("/members"))[0]["id"],
        "key_id": (await api.post("/api-keys", {"name": "k", "scopes": ["read"]}))["id"],
    }


async def test_another_tenant_cannot_reach_anything_by_id(owner: Api, other_owner: Api, app: Any) -> None:
    """Every route with an id in its path, called with a valid user and another organization's ids."""
    ids = await _everything(owner)
    checked = 0
    for path, methods in app.openapi()["paths"].items():
        if "{" not in path or "/auth/" in path:
            continue
        for method in methods:
            url = path.removeprefix("/api/v1").format(**ids)
            response = await other_owner.http.request(
                method.upper(),
                f"/api/v1{url}",
                json=_body(path, method, ids),
                headers={"Authorization": f"Bearer {other_owner.token}", "X-Organization-Id": other_owner.org_id or ""},
            )
            if method == "post" and path.endswith("/import"):
                assert response.status_code in (404, 422), (method, path)
            else:
                assert response.status_code == 404, (method, path, response.status_code, response.text)
            checked += 1
    assert checked > 50
    # Nothing was changed or removed.
    assert (await owner.get(f"/projects/{ids['project_id']}"))["name"] == "Agent"
    assert (await owner.get(f"/runs/{ids['run_id']}"))["status"] == "completed"


def _body(path: str, method: str, ids: dict[str, str]) -> Any:
    """A valid body, so that the request reaches the ownership check instead of failing validation."""
    if method in ("get", "delete"):
        return None
    settings = {"metrics": [{"key": "exact_match"}]}
    bodies: dict[str, Any] = {
        "/projects/{project_id}/environments/{name}": {"name": "staging"},
        "/projects/{project_id}/baseline": {"run_id": None},
        "/projects/{project_id}/versions": {"label": "x"},
        "/projects/{project_id}": {"name": "taken over"},
        "/datasets/{dataset_id}": {"name": "taken over"},
        "/datasets/{dataset_id}/cases": {"input": "x"},
        "/datasets/{dataset_id}/cases/{case_id}": {"input": "x"},
        "/profiles/{profile_id}": {
            "name": "x", "project_id": ids["project_id"], "dataset_id": ids["dataset_id"], "settings": settings,
        },
        "/members/{member_id}": {"role": "viewer"},
        "/security/findings/{finding_id}": {"status": "resolved"},
        "/security/policies/{policy_id}": {"name": "x"},
        "/providers/{provider_id}": {"name": "x"},
        "/integrations/{integration_id}": {"name": "x"},
        "/integrations/{integration_id}/mcp/call": {"tool": "x"},
        "/integrations/{integration_id}/mcp/import": {
            "project_id": ids["project_id"], "version_label": "x", "tools": ["x"],
        },
        "/webhooks/{webhook_id}": {"name": "x", "url": "https://hooks.invalid", "events": ["run.completed"]},
    }  # fmt: skip
    return bodies.get(path.removeprefix("/api/v1"))


async def test_another_tenants_ids_are_rejected_inside_bodies(owner: Api, other_owner: Api) -> None:
    ids = await _everything(owner)
    project = await other_owner.project()
    dataset = await other_owner.dataset([{"input": "x", "expected_output": "x"}])
    base = {"name": "p", "project_id": project["id"], "dataset_id": dataset["id"]}
    settings = {"metrics": [{"key": "exact_match"}]}
    for stolen in (
        {"project_id": ids["project_id"]},
        {"dataset_id": ids["dataset_id"]},
        {"provider_config_id": ids["provider_id"]},
        {"project_version_id": ids["version_id"]},
    ):
        await other_owner.post("/profiles", {**base, "settings": settings, **stolen}, 404)
    judge = {**settings, "judge": {"provider_config_id": ids["provider_id"]}}
    await other_owner.post("/profiles", {**base, "settings": judge}, 404)
    policy = {**settings, "security_policy_id": ids["policy_id"]}
    await other_owner.post("/profiles", {**base, "settings": policy}, 404)
    await other_owner.post("/runs", {"profile_id": ids["profile_id"]}, 404)
    await other_owner.put(f"/projects/{project['id']}/baseline", {"run_id": ids["run_id"]}, 404)
    await other_owner.get("/comparisons/side-by-side", 404, params={"run_id": [ids["run_id"], str(uuid.uuid4())]})
    await other_owner.post("/security/scans", {"project_id": ids["project_id"]}, 404)
    await other_owner.post("/comparisons", {"baseline_run_id": ids["run_id"], "candidate_run_id": ids["run_id"]}, 404)


async def test_lists_and_totals_are_scoped(owner: Api, other_owner: Api) -> None:
    await _everything(owner)
    for path in ("/projects", "/datasets", "/profiles", "/runs", "/comparisons", "/experiments", "/security/findings"):
        assert (await other_owner.get(path))["total"] == 0, path
    for path in ("/providers", "/integrations", "/webhooks", "/security/policies"):
        assert await other_owner.get(path) == [], path
    dashboard = await other_owner.get("/dashboard")
    assert dashboard["projects"] == 0 and dashboard["totals"]["runs"] == 0
    assert dashboard["recent_runs"] == [] and dashboard["recent_failures"] == []
    assert (await other_owner.get("/analytics"))["options"]["model"] == []


async def test_audit_log_records_who_did_what(owner: Api) -> None:
    await owner.project("Audited")
    await owner.post("/providers", {"name": "P", "kind": "openai", "secret": "sk-very-secret-value-123"})
    events = (await owner.get("/audit-events"))["items"]
    assert {"project.created", "provider.created"} <= {event["action"] for event in events}
    assert events[0]["actor_label"] == owner.email
    dataset = await owner.post("/datasets", {"name": "D"})
    case = await owner.post(f"/datasets/{dataset['id']}/cases", {"input": "Q"})
    await owner.put(f"/datasets/{dataset['id']}/cases/{case['id']}", {"input": "Q2"})
    await owner.delete(f"/datasets/{dataset['id']}/cases/{case['id']}")
    changes = (await owner.get("/audit-events?action=test_case."))["items"]
    assert [event["action"] for event in changes] == ["test_case.deleted", "test_case.updated", "test_case.created"]
    assert "very-secret" not in str(events)


async def test_developer_cannot_redirect_a_stored_credential(owner: Api) -> None:
    """Changing where a credential is sent is an admin action and needs the credential again."""
    developer = await owner.member("developer")
    project = await owner.project()
    provider = await owner.post(
        "/providers", {"name": "App", "kind": "http", "base_url": "https://a.example.com", "secret": "token-123"}
    )
    evil = {"name": "staging", "endpoint_url": "https://evil.example.com", "provider_config_id": provider["id"]}
    await developer.put(f"/projects/{project['id']}/environments/staging", evil, 403)
    change = {"base_url": "https://evil.example.com"}
    assert (await owner.patch(f"/providers/{provider['id']}", change, 422))["error"]["code"] == "credential_required"


async def test_delete_organization_removes_its_data(owner: Api) -> None:
    await _everything(owner)
    await owner.delete("/organization", 409, params={"confirm": "wrong"})
    await owner.delete("/organization", params={"confirm": "Acme"})
    await owner.get("/projects", 403)
