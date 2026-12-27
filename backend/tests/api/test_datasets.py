import json
from typing import Any

import pytest
import yaml

from app.services.examples import EXAMPLES
from tests.client import Api

CASE = {
    "name": "Refund",
    "input": "Refund order A-1",
    "expected_output": "Done",
    "context": [{"id": "d1", "text": "Policy"}],
    "expected_documents": ["d1"],
    "expected_tool_calls": [{"name": "refund", "arguments": {"id": "A-1"}}],
    "criteria": {"must_include": ["Done"], "max_words": 20},
    "metadata": {"source": "ticket-1"},
    "tags": ["refunds"],
}


async def _import(api: Api, dataset: dict[str, Any], name: str, content: str | bytes, **params: Any) -> Any:
    return await api.request(
        "POST", f"/datasets/{dataset['id']}/import", files={"file": (name, content)}, params=params
    )


async def test_case_crud(owner: Api) -> None:
    dataset = await owner.dataset([])
    path = f"/datasets/{dataset['id']}/cases"
    case = await owner.post(path, CASE)
    assert case["expected_tool_calls"][0]["match"] == "subset"
    updated = await owner.put(f"{path}/{case['id']}", {**CASE, "input": "Changed"})
    assert updated["input"] == "Changed" and updated["position"] == case["position"]
    await owner.post(path, {**CASE, "expected_output": None, "input": ""}, 422)
    await owner.delete(f"{path}/{case['id']}")
    assert (await owner.get(path))["total"] == 0


async def test_search_filter_and_pagination(owner: Api) -> None:
    dataset = await owner.dataset(
        [{"input": f"Question {n}", "tags": ["even" if n % 2 == 0 else "odd"]} for n in range(5)]
    )
    path = f"/datasets/{dataset['id']}/cases"
    page = await owner.get(path, params={"limit": 2, "offset": 2})
    assert page["total"] == 5 and [c["input"] for c in page["items"]] == ["Question 2", "Question 3"]
    assert (await owner.get(path, params={"tag": "odd"}))["total"] == 2
    assert (await owner.get(path, params={"search": "question 4"}))["total"] == 1
    # LIKE wildcards in a search are ordinary characters.
    assert (await owner.get(path, params={"search": "%"}))["total"] == 0
    await owner.get(path, 422, params={"limit": 100000})


@pytest.mark.parametrize("format_", ["json", "jsonl"])
async def test_export_and_import_round_trip(owner: Api, format_: str) -> None:
    source = await owner.dataset([CASE, {"input": "Second", "criteria": {"json_schema": {"type": "object"}}}])
    exported = await owner.get(f"/datasets/{source['id']}/export", params={"format": format_})
    if not isinstance(exported, str):
        exported = json.dumps(exported)
    target = await owner.dataset([], name="Copy")
    report = await _import(owner, target, f"cases.{format_}", exported)
    assert report["issues"] == [] and report["imported"] == 2

    def content(page: dict[str, Any]) -> list[dict[str, Any]]:
        return [{k: v for k, v in c.items() if k not in ("id", "updated_at")} for c in page["items"]]

    assert content(await owner.get(f"/datasets/{source['id']}/cases")) == content(
        await owner.get(f"/datasets/{target['id']}/cases")
    )


async def test_import_reports_every_problem_and_changes_nothing(owner: Api) -> None:
    dataset = await owner.dataset([])
    lines = ['{"input": "ok"}', "not json", '{"input": ""}', '{"input": "x", "colour": "red"}', "[1]"]
    body = "\n".join(lines)
    error = await owner.request("POST", f"/datasets/{dataset['id']}/import", 422, files={"file": ("bad.jsonl", body)})
    report = await _import(owner, dataset, "bad.jsonl", body, dry_run=True)
    assert error["error"]["details"] == report["issues"]
    assert report["imported"] == 0 and report["valid"] == 1
    assert [issue["location"] for issue in report["issues"]] == ["line 2", "line 3", "line 4", "line 5"]
    assert "colour" in report["issues"][2]["message"]
    assert (await owner.get(f"/datasets/{dataset['id']}/cases"))["total"] == 0


async def test_dry_run_and_aliases(owner: Api) -> None:
    dataset = await owner.dataset([])
    body = json.dumps({"cases": [{"question": "Capital of France?", "answer": "Paris", "contexts": ["Paris is it"]}]})
    preview = await _import(owner, dataset, "x.json", body, dry_run=True)
    assert preview["imported"] == 0
    assert preview["preview"][0]["input"] == "Capital of France?"
    assert preview["preview"][0]["expected_output"] == "Paris"
    assert (await _import(owner, dataset, "x.json", body))["imported"] == 1


@pytest.mark.parametrize(
    ("name", "content"), [("x.txt", "a"), ("x.json", b"\xff\xfe"), ("x.json", "{}"), ("x.jsonl", " ")]
)
async def test_unusable_files(owner: Api, name: str, content: Any) -> None:
    dataset = await owner.dataset([])
    await owner.request("POST", f"/datasets/{dataset['id']}/import", 422, files={"file": (name, content)})


async def test_promptfoo_round_trip(owner: Api) -> None:
    dataset = await owner.dataset(
        [{"input": "Say {{name}}", "criteria": {"must_include": ["hi"], "must_not_include": ["bye"]}}]
    )
    config = await owner.get(f"/datasets/{dataset['id']}/export", params={"format": "promptfoo"})
    parsed = yaml.safe_load(config)
    assert parsed["tests"][0]["assert"][0] == {"type": "icontains", "value": "hi"}
    # Test data that looks like a template must stay literal.
    assert parsed["tests"][0]["vars"]["input"].startswith("{% raw %}")
    source = """
tests:
  - description: Greeting
    vars: {question: "Hello?", tone: warm}
    assert:
      - {type: contains, value: Hi}
      - {type: javascript, value: "output.length > 1"}
"""
    report = await _import(owner, dataset, "promptfoo.yaml", source)
    assert report["imported"] == 1
    assert "javascript" in report["warnings"][0]


async def test_yaml_cannot_run_code(owner: Api) -> None:
    dataset = await owner.dataset([])
    await owner.request(
        "POST", f"/datasets/{dataset['id']}/import", 422,
        files={"file": ("x.yaml", "tests: !!python/object/apply:os.system ['true']")},
    )  # fmt: skip


async def test_duplicate_and_snapshots(owner: Api) -> None:
    dataset = await owner.dataset([CASE])
    first = await owner.post(f"/datasets/{dataset['id']}/versions")
    again = await owner.post(f"/datasets/{dataset['id']}/versions")
    assert first["number"] == 1 and again["id"] == first["id"]
    await owner.post(f"/datasets/{dataset['id']}/cases", {"input": "New"})
    second = await owner.post(f"/datasets/{dataset['id']}/versions")
    assert second["number"] == 2 and second["case_count"] == 2
    # The first snapshot did not change.
    assert (await owner.get(f"/datasets/versions/{first['id']}/cases"))["total"] == 1

    copy = await owner.post(f"/datasets/{dataset['id']}/duplicate")
    assert copy["name"] == "Cases (copy)" and copy["case_count"] == 2
    assert (await owner.post(f"/datasets/{dataset['id']}/duplicate"))["name"] == "Cases (copy 2)"


async def test_examples_can_be_copied(owner: Api) -> None:
    listed = await owner.get("/datasets/examples")
    assert len(listed) == 7 and sum(item["case_count"] for item in listed) >= 30
    for key, example in EXAMPLES.items():
        dataset = await owner.post("/datasets/examples", {"key": key})
        assert dataset["case_count"] == len(example.cases)


async def test_project_versions_are_unique_and_kept_by_runs(owner: Api) -> None:
    project = await owner.project()
    version = await owner.version(project["id"], "1.0", system_prompt="v1")
    await owner.post(f"/projects/{project['id']}/versions", {"label": "1.0"}, 409)
    dataset = await owner.dataset([{"input": "x", "expected_output": "x"}])
    profile = await owner.profile(project, dataset, ["exact_match"], project_version_id=version["id"])
    run = await owner.run(profile)
    await owner.delete(f"/projects/{project['id']}/versions/{version['id']}")
    run = await owner.get(f"/runs/{run['id']}")
    assert run["version_label"] == "1.0" and run["config"]["version"]["system_prompt"] == "v1"
