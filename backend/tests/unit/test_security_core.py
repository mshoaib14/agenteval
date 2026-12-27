import logging
import time
import uuid

import jwt
import pytest
from cryptography.fernet import Fernet
from pydantic import ValidationError

from app.core import security
from app.core.config import Settings, get_settings
from app.core.exceptions import UnauthorizedError
from app.schemas.cases import CasePayload
from app.schemas.versions import VersionConfig
from app.services.reports import safe_cell
from app.utils import outbound
from app.utils.outbound import BlockedDestinationError, check_url, is_public_address
from app.utils.redaction import REDACTED, redact
from app.utils.safe_regex import safe_search, validate_pattern


def test_passwords_use_argon2() -> None:
    hashed = security.hash_password("a long password")
    assert hashed.startswith("$argon2id$")
    assert security.verify_password("a long password", hashed)
    assert not security.verify_password("another password", hashed)
    assert not security.verify_password("a long password", None)


def test_access_token_round_trip_and_tampering() -> None:
    user, family = uuid.uuid4(), uuid.uuid4()
    token, _ = security.create_access_token(user, family)
    assert security.decode_access_token(token) == (user, family)
    settings = get_settings()
    claims = jwt.decode(token, options={"verify_signature": False})
    for bad in (
        jwt.encode(claims, "x" * 40, algorithm="HS256"),
        jwt.encode(claims, "", algorithm="none"),
        jwt.encode({**claims, "exp": int(time.time()) - 60}, settings.secret_key, algorithm="HS256"),
        jwt.encode({**claims, "aud": "other"}, settings.secret_key, algorithm="HS256"),
        "garbage",
    ):
        with pytest.raises(UnauthorizedError):
            security.decode_access_token(bad)


def test_secret_encryption_and_key_rotation(monkeypatch: pytest.MonkeyPatch) -> None:
    old, new = Fernet.generate_key().decode(), Fernet.generate_key().decode()
    monkeypatch.setattr(get_settings(), "encryption_keys", [old])
    sealed = security.encrypt_secret("sk-live-1")
    assert "sk-live-1" not in sealed
    monkeypatch.setattr(get_settings(), "encryption_keys", [new, old])
    assert security.decrypt_secret(sealed) == "sk-live-1"


def test_production_refuses_development_keys() -> None:
    with pytest.raises(ValidationError, match="SECRET_KEY"):
        Settings(environment="production", _env_file=None)
    with pytest.raises(ValidationError, match="ENCRYPTION_KEYS"):
        Settings(environment="production", secret_key="s" * 40, _env_file=None)


def test_redaction() -> None:
    clean = redact(
        {
            "api_key": "abc",
            "nested": [{"Authorization": "Bearer abcdefghijklmnop"}],
            "text": "used sk-ant-REDACTED today",
            "input_tokens": 12,
        }
    )
    assert clean["api_key"] == REDACTED
    assert clean["nested"][0]["Authorization"] == REDACTED
    assert "abcdefghijkl" not in clean["text"]
    assert clean["input_tokens"] == 12


@pytest.mark.parametrize(
    "address",
    ["127.0.0.1", "10.1.2.3", "172.16.0.1", "192.168.1.1", "169.254.169.254", "0.0.0.0", "100.64.0.1", "224.0.0.1",
     "::1", "fd00::1", "fe80::1", "::ffff:127.0.0.1", "64:ff9b::7f00:1", "2002:7f00:1::"],
)  # fmt: skip
def test_private_addresses_are_blocked(address: str) -> None:
    assert not is_public_address(address)


def test_public_addresses_are_allowed() -> None:
    assert is_public_address("1.1.1.1") and is_public_address("2606:4700:4700::1111")


@pytest.mark.parametrize(
    "url",
    [
        "http://example.com",
        "file:///etc/passwd",
        "ftp://example.com",
        "https://user:pw@example.com",
        "https://",
        "nope",
    ],
)
def test_bad_urls_are_rejected(url: str) -> None:
    with pytest.raises(BlockedDestinationError):
        check_url(url)


def test_outbound_allowlist(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "outbound_allowed_hosts", ["*.example.com"])
    assert check_url("https://api.example.com/x")
    with pytest.raises(BlockedDestinationError):
        check_url("https://evil.test/x")


async def test_one_private_dns_answer_blocks_the_host(monkeypatch: pytest.MonkeyPatch) -> None:
    import asyncio

    async def resolve(*_: object, **__: object) -> list[tuple[object, ...]]:
        return [(2, 1, 6, "", ("1.1.1.1", 443)), (2, 1, 6, "", ("10.0.0.5", 443))]

    monkeypatch.setattr(asyncio.get_running_loop(), "getaddrinfo", resolve)
    with pytest.raises(BlockedDestinationError, match="private"):
        await outbound.resolve_checked("rebind.example.com", 443)


async def test_the_connection_goes_to_the_checked_address(monkeypatch: pytest.MonkeyPatch) -> None:
    """DNS rebinding: the host is resolved once and the checked address is dialled."""
    import httpx2

    lookups, dialled = [], []

    async def resolve(host: str, port: int) -> str:
        lookups.append(host)
        return "1.1.1.1"

    async def send(self: object, request: httpx2.Request) -> httpx2.Response:
        dialled.append((request.url.host, request.headers["host"], request.extensions["sni_hostname"]))
        return httpx2.Response(200, json={})

    monkeypatch.setattr(outbound, "resolve_checked", resolve)
    monkeypatch.setattr(httpx2.AsyncHTTPTransport, "handle_async_request", send)
    async with outbound.guarded_client() as client:
        await client.get("https://api.example.com/x")
    assert lookups == ["api.example.com"]
    assert dialled == [("1.1.1.1", "api.example.com", "api.example.com")]


def test_user_regex_is_time_limited() -> None:
    started = time.perf_counter()
    with pytest.raises(ValueError, match="longer than"):
        safe_search(r"(a|aa)+$", "a" * 60 + "!")
    assert time.perf_counter() - started < 2
    with pytest.raises(ValueError, match="Invalid"):
        validate_pattern("(")


def test_spreadsheet_formulas_are_neutralised() -> None:
    assert safe_cell("=HYPERLINK(1)") == "'=HYPERLINK(1)"
    assert safe_cell("  @SUM(1)") == "'  @SUM(1)"
    assert safe_cell("plain") == "plain"
    assert safe_cell(-3) == -3


def test_case_payload_validation() -> None:
    assert CasePayload(input="x", context=["a", "b"]).context[1].id == "doc-2"
    for bad in (
        {"input": ""},
        {"input": "x", "unknown": 1},
        {"input": "x", "criteria": {"json_schema": {"type": "nonsense"}}},
        {"input": "x", "criteria": {"min_words": 5, "max_words": 1}},
    ):
        with pytest.raises(ValidationError):
            CasePayload.model_validate(bad)


def test_version_config_validation() -> None:
    with pytest.raises(ValidationError, match="input"):
        VersionConfig(user_template="no placeholder")
    with pytest.raises(ValidationError):
        VersionConfig.model_validate({"tools": [{"name": "has spaces"}]})


def test_logs_are_json_and_redacted(capsys: pytest.CaptureFixture[str]) -> None:
    import json

    from app.core.logging import configure_logging, get_logger

    configure_logging()
    logging.getLogger().setLevel(logging.INFO)
    get_logger("test").warning("provider_failed", api_key="sk-secret", note="Bearer abcdefghijklmnopqrst")
    captured = capsys.readouterr()
    line = json.loads((captured.out + captured.err).strip().splitlines()[-1])
    assert line["event"] == "provider_failed" and line["api_key"] == REDACTED
    assert "abcdefghijklmnopqrst" not in line["note"]
