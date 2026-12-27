#!/usr/bin/env python3
"""Run an AgentEval profile and fail the build when its release gates fail.

Needs only the Python standard library. Settings come from the environment:

  AGENTEVAL_URL        Base URL of your AgentEval, e.g. https://agenteval.example.com
  AGENTEVAL_API_KEY    API key with the read and evaluate scopes. Keep it in a secret.
  AGENTEVAL_PROFILE    Name or id of the evaluation profile
  AGENTEVAL_MODEL      Optional model override
  AGENTEVAL_VERSION_ID Optional project version id
  AGENTEVAL_TIMEOUT    Seconds to wait for the result (default 1800)
  AGENTEVAL_REPORT_DIR Optional directory for report.json and junit.xml

Exit codes: 0 passed, 1 gates failed or run failed, 2 could not get a result.
"""

import hashlib
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path


class GateError(Exception):
    pass


def env(name, default=""):
    return os.environ.get(name, "").strip() or default


class Client:
    def __init__(self, url, key):
        parts = urllib.parse.urlsplit(url)
        local = parts.hostname in ("localhost", "127.0.0.1", "host.docker.internal")
        if parts.scheme != "https" and not (parts.scheme == "http" and local):
            raise GateError("AGENTEVAL_URL must use https, so the API key is not sent in clear text.")
        self.base = url.rstrip("/") + "/api/v1"
        self.key = key

    def send(self, method, path, body=None, headers=None, attempts=5):
        """Repeats are safe: reads change nothing, and starting a run carries an idempotency key."""
        data = json.dumps(body).encode() if body is not None else None
        for attempt in range(attempts):
            request = urllib.request.Request(self.base + path, data=data, method=method)  # noqa: S310 - scheme checked above
            request.add_header("Authorization", f"Bearer {self.key}")
            request.add_header("Content-Type", "application/json")
            request.add_header("User-Agent", "AgentEval-Gate/1.0")
            for name, value in (headers or {}).items():
                request.add_header(name, value)
            try:
                with urllib.request.urlopen(request, timeout=30) as response:  # noqa: S310
                    return response.read()
            except urllib.error.HTTPError as exc:
                detail = exc.read().decode(errors="replace")
                try:
                    detail = json.loads(detail)["error"]["message"]
                except (ValueError, KeyError, TypeError):
                    detail = detail[:200]
                if exc.code != 429 and exc.code < 500:
                    raise GateError(f"AgentEval answered {exc.code}: {detail}") from exc
                problem = f"AgentEval answered {exc.code}: {detail}"
            except (urllib.error.URLError, TimeoutError, ConnectionError) as exc:
                problem = f"Could not reach AgentEval: {getattr(exc, 'reason', exc)}"
            if attempt == attempts - 1:
                raise GateError(problem)
            time.sleep(2**attempt)


def github_source():
    source = {
        "repository": env("GITHUB_REPOSITORY"),
        # For pull requests GITHUB_SHA is a temporary merge commit, so the workflow passes the head commit.
        "commit_sha": env("AGENTEVAL_COMMIT_SHA", env("GITHUB_SHA")),
        "branch": env("GITHUB_HEAD_REF", env("GITHUB_REF_NAME")),
        "pull_request": int(env("AGENTEVAL_PULL_REQUEST", "0")) or None,
    }
    if source["repository"] and env("GITHUB_RUN_ID"):
        server = env("GITHUB_SERVER_URL", "https://github.com")
        source["build_url"] = f"{server}/{source['repository']}/actions/runs/{env('GITHUB_RUN_ID')}"
    return {name: value for name, value in source.items() if value}


def cell(value):
    return str(value).replace("|", "\\|").replace("\n", " ")


def number(value):
    return "not measured" if value is None else f"{value:.4g}"


def summary(result):
    heading = "passed" if result["passed"] else "failed"
    lines = [f"## AgentEval gate {heading}", "", result["message"], ""]
    if result["gates"]:
        lines += ["| Gate | Required | Actual | Result |", "| --- | --- | --- | --- |"]
        for gate in result["gates"]:
            state = "passed" if gate["passed"] else "failed" if gate["blocking"] else "warning"
            required = f"{gate['operator']} {gate['value']:g}"
            lines.append(f"| {cell(gate['label'])} | {required} | {number(gate['actual'])} | {state} |")
        lines.append("")
    if result.get("regression_decision"):
        lines += [f"Regression check against the baseline: {result['regression_decision']}", ""]
    lines.append(f"[Open the run in AgentEval]({result['url']})")
    return "\n".join(lines) + "\n"


def main():
    missing = [name for name in ("AGENTEVAL_URL", "AGENTEVAL_API_KEY", "AGENTEVAL_PROFILE") if not env(name)]
    if missing:
        raise GateError(f"Missing settings: {', '.join(missing)}")
    client = Client(env("AGENTEVAL_URL"), env("AGENTEVAL_API_KEY"))
    body = {"profile": env("AGENTEVAL_PROFILE"), "source": github_source()}
    if env("AGENTEVAL_MODEL"):
        body["model"] = env("AGENTEVAL_MODEL")
    if env("AGENTEVAL_VERSION_ID"):
        body["project_version_id"] = env("AGENTEVAL_VERSION_ID")
    identity = [
        env("GITHUB_RUN_ID"),
        env("GITHUB_RUN_ATTEMPT"),
        env("GITHUB_JOB"),
        body["profile"],
        env("AGENTEVAL_MODEL"),
    ]
    text = "|".join(identity) if identity[0] else str(time.time_ns())
    headers = {"Idempotency-Key": "ci-" + hashlib.sha256(text.encode()).hexdigest()}
    result = json.loads(client.send("POST", "/ci/evaluations", body, headers))
    print(f"Started run {result['id']}\n{result['url']}", flush=True)

    deadline = time.monotonic() + float(env("AGENTEVAL_TIMEOUT", "1800"))
    seen = -1
    while not result["finished"]:
        if time.monotonic() > deadline:
            raise GateError("The run did not finish in time. It continues in AgentEval.")
        time.sleep(float(env("AGENTEVAL_POLL_SECONDS", "3")))
        result = json.loads(client.send("GET", f"/ci/evaluations/{result['id']}"))
        if result["completed_cases"] != seen:
            seen = result["completed_cases"]
            print(f"{seen} of {result['total_cases']} cases", flush=True)

    text = summary(result)
    print(text)
    if env("GITHUB_STEP_SUMMARY"):
        with open(env("GITHUB_STEP_SUMMARY"), "a", encoding="utf-8") as file:
            file.write(text)
    if env("GITHUB_OUTPUT"):
        with open(env("GITHUB_OUTPUT"), "a", encoding="utf-8") as file:
            file.write(
                f"run-id={result['id']}\nrun-url={result['url']}\npassed={str(bool(result['passed'])).lower()}\n"
            )
    if env("AGENTEVAL_REPORT_DIR"):
        folder = Path(env("AGENTEVAL_REPORT_DIR"))
        folder.mkdir(parents=True, exist_ok=True)
        for format_, name in (("json", "report.json"), ("junit", "junit.xml")):
            (folder / name).write_bytes(client.send("GET", f"/runs/{result['id']}/export?format={format_}"))
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    try:
        sys.exit(main())
    except GateError as error:
        print(f"::error::{error}" if env("GITHUB_ACTIONS") else f"Error: {error}", file=sys.stderr)
        sys.exit(2)
