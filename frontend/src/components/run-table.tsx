"use client";

import type { ReactNode } from "react";

import type { RunSummary } from "@/lib/api/types";
import { formatCost, formatDuration, formatPercent, formatScore } from "@/lib/utils";

import { CaseStrip, StatusBadge } from "./status";
import { RowLink, Table, Time } from "./ui/display";

/** A run's verdict: its gate when it has one, otherwise how it ended. */
export function RunVerdict({ run }: { run: Pick<RunSummary, "status" | "gate_decision"> }) {
  if (run.status === "completed" && run.gate_decision)
    return <StatusBadge status={run.gate_decision} label={`Gate ${run.gate_decision}`} />;
  return <StatusBadge status={run.status} label={run.status === "failed" ? "Did not finish" : undefined} />;
}

export function runHref(run: Pick<RunSummary, "id" | "kind">) {
  return run.kind === "security" ? `/security/${run.id}` : `/evaluations/${run.id}`;
}

export function RunTable({ runs, select }: { runs: RunSummary[]; select?: (run: RunSummary) => ReactNode }) {
  return (
    <Table>
      <thead>
        <tr>
          {select && <th scope="col" aria-label="Select" className="w-8" />}
          <th scope="col">Run</th>
          <th scope="col">Result</th>
          <th scope="col">Cases</th>
          <th scope="col">Pass rate</th>
          <th scope="col">Score</th>
          <th scope="col">P95 latency</th>
          <th scope="col">Cost</th>
          <th scope="col">Started</th>
        </tr>
      </thead>
      <tbody>
        {runs.map((run) => (
          <tr key={run.id}>
            {select && <td>{select(run)}</td>}
            <td className="max-w-72">
              <RowLink href={runHref(run)} className="block truncate">
                {run.name}
              </RowLink>
              <span className="block truncate text-xs text-ink-3">
                {run.model}
                {run.version_label && `, version ${run.version_label}`}
              </span>
            </td>
            <td>
              <RunVerdict run={run} />
            </td>
            <td>
              {run.strip ? (
                <CaseStrip strip={run.strip} className="w-32" />
              ) : (
                `${run.completed_cases} of ${run.total_cases}`
              )}
            </td>
            <td>{formatPercent(run.pass_rate)}</td>
            <td>{formatScore(run.score)}</td>
            <td>{formatDuration(run.latency_p95_ms)}</td>
            <td>{formatCost(run.cost_usd)}</td>
            <td className="text-ink-2">
              <Time iso={run.created_at} />
            </td>
          </tr>
        ))}
      </tbody>
    </Table>
  );
}
