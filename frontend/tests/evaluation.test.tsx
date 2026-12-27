import { screen, waitFor, within } from "@testing-library/react";
import { useState } from "react";
import { describe, expect, it, vi } from "vitest";

import { ProfileBuilder } from "@/components/profile-builder";
import { ResultsTable } from "@/components/results-table";
import { GateTable, MetricTable, RunProgress } from "@/components/run-parts";
import type { MetricInfo, RunDetail } from "@/lib/api/types";
import { type Draft, emptyDraft } from "@/lib/profile";

import { failure, page, renderApp } from "./app";

const metric = (key: string, name: string, category = "quality") =>
  ({
    key,
    name,
    description: `About ${name}.`,
    category,
    scope: "case",
    methods: ["deterministic"],
    default_threshold: 0.7,
    requirements: "Expected output",
    available: true,
  }) as unknown as MetricInfo;

function Builder({ onDraft }: { onDraft: (draft: Draft) => void }) {
  const [draft, setDraft] = useState(emptyDraft());
  onDraft(draft);
  return <ProfileBuilder draft={draft} update={setDraft} />;
}

describe("evaluation configuration", () => {
  const routes = {
    "GET /projects": page([{ id: "p1", name: "Support", type: "ai_agent", tags: [], environments: [] }]),
    "GET /projects/p1/versions": [],
    "GET /datasets": page([
      { id: "d1", name: "Refunds", category: "structured_output", case_count: 4, project_id: "p1", tags: [] },
    ]),
    "GET /providers": [],
    "GET /metrics": [
      metric("json_schema_validity", "JSON schema validity"),
      metric("instruction_adherence", "Instruction adherence"),
      metric("exact_match", "Exact match"),
    ],
  };

  it("chooses metrics and gates", async () => {
    let draft = emptyDraft();
    const { user } = renderApp(<Builder onDraft={(next) => (draft = next)} />, { routes });
    await screen.findByRole("option", { name: "Support" });
    await user.selectOptions(screen.getByLabelText("Project"), "Support");
    await user.selectOptions(
      screen.getByLabelText("Dataset"),
      await screen.findByRole("option", { name: /Refunds/ }),
    );
    await user.click(await screen.findByRole("button", { name: /recommended metrics/i }));
    expect(draft).toMatchObject({ project_id: "p1", dataset_id: "d1" });
    expect(draft.settings.metrics.map((item) => item.key)).toEqual([
      "json_schema_validity",
      "instruction_adherence",
    ]);

    await user.click(screen.getByRole("checkbox", { name: /Exact match/ }));
    expect(draft.settings.metrics).toHaveLength(3);
    await user.click(screen.getByRole("button", { name: /Add a gate/ }));
    expect(draft.settings.gates).toHaveLength(2);
  });
});

const run = {
  id: "r1",
  status: "completed",
  strip: "pf",
  total_cases: 2,
  completed_cases: 2,
  passed_cases: 1,
  failed_cases: 1,
  error_cases: 0,
  skipped_cases: 0,
  gate_results: [
    {
      label: "Pass rate",
      operator: ">=",
      value: 0.9,
      actual: 0.5,
      passed: false,
      blocking: true,
      note: null,
    },
    {
      label: "Faithfulness",
      operator: ">=",
      value: 0.8,
      actual: null,
      passed: false,
      blocking: false,
      note: "Not measured",
    },
  ],
  summary: {
    metrics: [
      {
        key: "exact_match",
        name: "Exact match",
        mean: 0.5,
        threshold: 1,
        passed: 1,
        failed: 1,
        not_applicable: 0,
        errors: 0,
        method: "deterministic",
        required: true,
      },
    ],
  },
} as unknown as RunDetail;

describe("results", () => {
  it("shows the outcome of each gate, and why one has no value", async () => {
    renderApp(<GateTable run={run} />);
    const [, first, second] = await screen.findAllByRole("row");
    expect(first).toHaveTextContent("Pass rateAt least 0.90.5Failed");
    expect(second).toHaveTextContent("Not measuredWarning");
  });

  it("goes from a metric to its failed cases", async () => {
    const onFilter = vi.fn();
    const { user } = renderApp(<MetricTable run={run} onFilter={onFilter} />);
    await user.click(await screen.findByRole("button", { name: "Show the 1 cases that failed Exact match" }));
    expect(onFilter).toHaveBeenCalledWith("exact_match");
  });

  it("reports progress in words", async () => {
    renderApp(<RunProgress run={{ ...run, status: "running", completed_cases: 1 }} />);
    expect(await screen.findByRole("status")).toHaveTextContent("1 of 2 cases done");
  });

  const filters = { status: "failed", metric: "", search: "", page: 1 };
  const table = (
    <ResultsTable runId="r1" live={false} metrics={[]} filters={filters} onChange={() => undefined} />
  );

  it("asks for failed cases and links to them", async () => {
    const row = {
      id: "c1",
      position: 2,
      case_name: "Refund",
      input: "Refund A-1",
      status: "failed",
      failure_category: "wrong_tool",
      score: 0.25,
      output: "No.",
      latency_ms: 1500,
      cost_usd: null,
    };
    const { sent } = renderApp(table, { routes: { "GET /runs/r1/results": page([row]) } });
    const link = await screen.findByRole("link", { name: "Refund" });
    expect(link).toHaveAttribute("href", "/evaluations/r1/cases/c1");
    expect(within(link.closest("tr")!).getByText("Wrong tool")).toBeVisible();
    expect(sent("GET /runs/r1/results")[0]?.query).toMatchObject({ status: "failed", offset: "0" });
    expect(sent("GET /runs/r1/results")[0]?.headers.get("Authorization")).toBeTruthy();
  });

  it("explains an empty result and an error", async () => {
    const { unmount } = renderApp(table, { routes: { "GET /runs/r1/results": page([]) } });
    expect(await screen.findByText("No matching cases")).toBeVisible();
    unmount();
    renderApp(table, {
      routes: { "GET /runs/r1/results": failure(404, "not_found", "This run does not exist.") },
    });
    await waitFor(() => expect(screen.getByText(/This run does not exist/)).toBeVisible());
  });
});
