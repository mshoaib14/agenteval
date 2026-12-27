import base64
import hashlib
import uuid
from typing import Any

import httpx2
import pytest

from app.core.config import get_settings
from app.services import auth as auth_service
from tests.client import PASSWORD, Api

COOKIE = "agenteval_refresh"


def _email() -> str:
    return f"user-{uuid.uuid4().hex[:10]}@example.com"


async def test_register_login_logout(http: httpx2.AsyncClient) -> None:
    email = _email()
    api = Api(http)
    session = await api.register(email.upper())
    assert session["user"]["email"] == email
    assert "password" not in str(session)
    assert (await api.get("/auth/me"))["email"] == email

    cookie = http.cookies.jar
    refresh = next(item for item in cookie if item.name == COOKIE)
    assert refresh.path == "/api/v1/auth"
    assert refresh.has_nonstandard_attr("HttpOnly") and refresh.get_nonstandard_attr("SameSite") == "strict"

    await api.post("/auth/logout")
    # The access token stops working at once, not when it expires.
    await api.get("/auth/me", 401)
    await Api(http).post("/auth/login", {"email": email, "password": PASSWORD})


async def test_registration_rules(anonymous: Api) -> None:
    email = _email()
    body = {"email": email, "name": "A", "password": PASSWORD}
    await anonymous.post("/auth/register", body)
    error = await anonymous.post("/auth/register", body, 409)
    assert error["error"]["code"] == "email_taken"
    for bad in ({"password": "short"}, {"password": "aaaaaaaaaaaaaa"}, {"email": "nope"}, {"extra": 1}):
        error = await anonymous.post("/auth/register", {**body, "email": _email(), **bad}, 422)
        # Validation errors never repeat the submitted values.
        assert "aaaaaaaa" not in str(error)


async def test_login_failures_look_the_same(anonymous: Api) -> None:
    email = _email()
    await anonymous.register(email)
    wrong = await anonymous.post("/auth/login", {"email": email, "password": "wrong password"}, 401)
    unknown = await anonymous.post("/auth/login", {"email": _email(), "password": "wrong password"}, 401)
    assert wrong["error"]["message"] == unknown["error"]["message"]


async def test_refresh_rotation_and_reuse_detection(http: httpx2.AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    api = Api(http)
    await api.register(_email())
    first = http.cookies[COOKIE]
    await api.post("/auth/refresh")
    second = http.cookies[COOKIE]
    assert second != first

    async def refresh_with(token: str) -> httpx2.Response:
        http.cookies.clear()
        return await http.post("/api/v1/auth/refresh", headers={"Cookie": f"{COOKIE}={token}"})

    # Two tabs refreshing together is not theft.
    assert (await refresh_with(first)).status_code == 200
    # Outside the grace period the reuse of an old token ends every session in the family.
    monkeypatch.setattr(auth_service, "REUSE_GRACE", auth_service.timedelta(0))
    assert (await refresh_with(first)).status_code == 401
    assert (await refresh_with(second)).status_code == 401


async def test_password_change_ends_sessions(http: httpx2.AsyncClient) -> None:
    api = Api(http)
    await api.register(_email())
    body = {"current_password": "wrong", "new_password": "a brand new password"}
    await api.post("/auth/password", body, 401)
    await api.post("/auth/password", {**body, "current_password": PASSWORD})
    await api.get("/auth/me", 401)
    await api.post("/auth/login", {"email": api.email, "password": PASSWORD}, 401)
    await api.post("/auth/login", {"email": api.email, "password": "a brand new password"})


async def test_authentication_is_required(anonymous: Api) -> None:
    for path in ("/projects", "/runs", "/auth/me", "/dashboard", "/api-keys"):
        await anonymous.get(path, 401)
    anonymous.token = "aev_not-a-real-key-000000000000"
    await anonymous.get("/projects", 401)


async def test_registration_can_be_closed(anonymous: Api, owner: Api, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "registration_enabled", False)
    body = {"email": _email(), "name": "A", "password": PASSWORD}
    assert (await anonymous.post("/auth/register", body, 403))["error"]["code"] == "registration_closed"
    # Invitations still work.
    assert (await (await owner.member("viewer")).get("/organization"))["name"] == "Acme"


async def test_invitations(owner: Api, http: httpx2.AsyncClient) -> None:
    email = _email()
    invitation = await owner.post("/invitations", {"email": email, "role": "developer"})
    token = invitation["accept_url"].rsplit("/", 1)[1]
    assert (await Api(http).get(f"/auth/invitations/{token}"))["organization_name"] == "Acme"

    stranger = Api(http)
    await stranger.register(_email())
    await stranger.post(f"/auth/invitations/{token}/accept", expect=403)

    invited = Api(http)
    await invited.register(email)
    membership = await invited.post(f"/auth/invitations/{token}/accept")
    assert (membership["organization"]["id"], membership["role"]) == (owner.org_id, "developer")
    invited.org_id = owner.org_id
    assert (await invited.get("/organization"))["id"] == owner.org_id
    # One use only.
    await Api(http).get(f"/auth/invitations/{token}", 422)


async def test_rate_limit_on_sign_in(anonymous: Api, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "auth_rate_limit_per_minute", 0)
    response = await anonymous.http.post("/api/v1/auth/login", json={"email": _email(), "password": "x"})
    assert response.status_code == 429
    assert response.headers["retry-after"] == "60"
    assert response.json()["error"]["code"] == "rate_limited"


async def test_response_headers_and_errors(http: httpx2.AsyncClient) -> None:
    response = await http.get("/api/v1/projects")
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["x-frame-options"] == "DENY"
    assert response.json()["error"]["request_id"] == response.headers["x-request-id"]
    missing = await http.get("/api/v1/nope")
    assert missing.status_code == 404 and missing.json()["error"]["code"] == "http_error"


async def test_cors_allows_only_configured_origins(http: httpx2.AsyncClient) -> None:
    async def preflight(origin: str) -> httpx2.Headers:
        headers = {"Origin": origin, "Access-Control-Request-Method": "GET"}
        return (await http.options("/api/v1/projects", headers=headers)).headers

    assert (await preflight("http://localhost:3000"))["access-control-allow-origin"] == "http://localhost:3000"
    assert "access-control-allow-origin" not in await preflight("https://evil.test")


async def test_oversized_bodies_are_rejected(http: httpx2.AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "max_request_bytes", 1000)
    declared = await http.post("/api/v1/auth/login", content=b"x" * 2000)
    assert declared.status_code == 413

    async def chunks() -> Any:
        for _ in range(20):
            yield b"x" * 100

    # Chunked, so there is no Content-Length to check.
    undeclared = await http.post("/api/v1/auth/login", content=chunks(), headers={"Content-Type": "application/json"})
    assert undeclared.status_code == 413


async def test_health(http: httpx2.AsyncClient) -> None:
    ready = await http.get("/api/v1/health/ready")
    assert ready.json() == {"status": "ok", "database": "ok", "redis": "ok"}


async def test_api_reference_runs_only_its_pinned_script(http: httpx2.AsyncClient) -> None:
    response = await http.get("/api/docs")
    policy = response.headers["content-security-policy"]
    inline = response.text.split("<script>")[1].split("</script>")[0]
    digest = base64.b64encode(hashlib.sha256(inline.encode()).digest()).decode()
    assert response.status_code == 200 and f"'sha256-{digest}'" in policy
    assert response.text.count('integrity="sha384-') == 2 and "'unsafe-inline'" not in policy.split("style-src")[0]
    assert (await http.get("/api/openapi.json")).json()["info"]["title"] == "AgentEval API"
