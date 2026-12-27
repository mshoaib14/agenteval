"""The GitHub Action's script against a small HTTP server that plays back API replies."""

import json
import os
import subprocess
import sys
import threading
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import pytest

SCRIPT = Path(__file__).parents[3] / "integrations" / "github-action" / "agenteval_gate.py"
KEY = "aev_secret-key-for-tests"


def reply(finished: bool, passed: bool | None = None) -> dict[str, Any]:
    gate = {"label": "Pass rate", "operator": ">=", "value": 0.9, "actual": 0.5, "passed": passed, "blocking": True}
    return {
        "id": "r1", "finished": finished, "passed": passed, "message": "Done.", "completed_cases": 2, "total_cases": 2,
        "gates": [gate], "regression_decision": None, "url": "https://agenteval.test/evaluations/r1",
    }  # fmt: skip


@pytest.fixture
def server() -> Iterator[ThreadingHTTPServer]:
    class Handler(BaseHTTPRequestHandler):
        def _answer(self) -> None:
            length = int(self.headers.get("Content-Length") or 0)
            body = json.loads(self.rfile.read(length)) if length else None
            self.server.seen.append((self.command, self.path, dict(self.headers), body))  # type: ignore[attr-defined]
            status, data = self.server.replies.pop(0)  # type: ignore[attr-defined]
            self.send_response(status)
            self.end_headers()
            self.wfile.write(json.dumps(data).encode())

        do_GET = do_POST = _answer

        def log_message(self, *_: Any) -> None:
            return None

    httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    httpd.seen, httpd.replies = [], []  # type: ignore[attr-defined]
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield httpd
    httpd.shutdown()


def gate(server: Any, replies: list[Any], **extra: str) -> subprocess.CompletedProcess[str]:
    server.replies.extend(replies)
    settings = {
        "PATH": os.environ["PATH"],
        "AGENTEVAL_URL": f"http://127.0.0.1:{server.server_port}",
        "AGENTEVAL_API_KEY": KEY,
        "AGENTEVAL_PROFILE": "Release gate",
        "AGENTEVAL_POLL_SECONDS": "0.01",
        **extra,
    }
    return subprocess.run([sys.executable, str(SCRIPT)], env=settings, capture_output=True, text=True, timeout=30)


@pytest.mark.parametrize(("passed", "code"), [(True, 0), (False, 1)])
def test_verdict_sets_the_exit_code(server: Any, tmp_path: Path, passed: bool, code: int) -> None:
    github = {
        "GITHUB_ACTIONS": "true", "GITHUB_REPOSITORY": "acme/app", "GITHUB_SHA": "a" * 40, "GITHUB_RUN_ID": "42",
        "AGENTEVAL_COMMIT_SHA": "b" * 40, "AGENTEVAL_PULL_REQUEST": "7", "GITHUB_HEAD_REF": "feature",
        "GITHUB_STEP_SUMMARY": str(tmp_path / "summary.md"), "GITHUB_OUTPUT": str(tmp_path / "output"),
        "AGENTEVAL_REPORT_DIR": str(tmp_path / "reports"),
    }  # fmt: skip
    replies = [(202, reply(False)), (200, reply(False)), (200, reply(True, passed)), (200, {}), (200, {})]
    done = gate(server, replies, **github)
    assert done.returncode == code, done.stderr
    _, path, headers, body = server.seen[0]
    assert path == "/api/v1/ci/evaluations" and headers["Authorization"] == f"Bearer {KEY}"
    assert body["source"] == {
        "repository": "acme/app", "commit_sha": "b" * 40, "branch": "feature", "pull_request": 7,
        "build_url": "https://github.com/acme/app/actions/runs/42",
    }  # fmt: skip
    assert f"passed={str(passed).lower()}" in (tmp_path / "output").read_text()
    assert "| Pass rate | >= 0.9 | 0.5 |" in (tmp_path / "summary.md").read_text()
    assert (tmp_path / "reports" / "junit.xml").exists()
    assert KEY not in done.stdout + done.stderr


def test_errors_exit_with_2(server: Any) -> None:
    done = gate(server, [(401, {"error": {"message": "Sign in again."}})])
    assert done.returncode == 2 and "Sign in again." in done.stderr


def test_a_retry_repeats_the_same_idempotency_key(server: Any) -> None:
    done = gate(server, [(503, {}), (202, reply(True, True))])
    assert done.returncode == 0
    first, second = server.seen
    assert first[2]["Idempotency-Key"] == second[2]["Idempotency-Key"]


def test_plain_http_is_refused(server: Any) -> None:
    done = gate(server, [], AGENTEVAL_URL="http://agenteval.example.com")
    assert done.returncode == 2 and "https" in done.stderr
