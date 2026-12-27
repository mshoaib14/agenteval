"use client";

import { ChevronDown } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { toast } from "sonner";

import { api } from "@/lib/api/client";
import type { GateResult, MetricAggregate, ProjectOut, RunDetail } from "@/lib/api/types";
import { useAction, useApi } from "@/lib/hooks";
import { isActive } from "@/lib/run";
import { useSession } from "@/lib/session";
import { formatNumber, formatScore, humanize, label } from "@/lib/utils";

import { ScoreMeter } from "./charts";
import { METHOD_LABELS } from "./profile-builder";
import { CaseStrip, StatusBadge, StripLegend } from "./status";
import { Button } from "./ui/button";
import { Confirm } from "./ui/dialog";
import { DefinitionList, Table, Time } from "./ui/display";
import { Menu, MenuItem } from "./ui/menu";

export function RunActions({ run }: { run: RunDetail }) {
  const router = useRouter();
  const { can } = useSession();
  const project = useApi<ProjectOut>(`/projects/${run.project_id}`);
  const isBaseline = project.data?.baseline_run_id === run.id;
  const security = run.kind === "security";
  const again = useAction(
    () =>
      api.post<RunDetail>("/runs", {
        profile_id: run.profile_id,
        project_version_id: run.project_version_id,
      }),
    { onSuccess: (created) => router.push(`/evaluations/${created.id}`) },
  );
  const cancel = useAction(() => api.post(`/runs/${run.id}/cancel`), {
    success: "Cancelling. Finished cases are kept.",
  });
  const baseline = useAction(
    () => api.put(`/projects/${run.project_id}/baseline`, { run_id: isBaseline ? null : run.id }),
    { success: isBaseline ? "Baseline removed." : "Baseline set. New runs are compared with this one." },
  );
  const remove = useAction(() => api.delete(`/runs/${run.id}`), {
    success: "Run deleted.",
    onSuccess: () => router.push(security ? "/security" : "/evaluations"),
  });
  const download = (format: string, extension: string) =>
    api
      .download(`/runs/${run.id}/export`, { format }, `run.${extension}`)
      .catch((error: Error) => toast.error(error.message));

  if (isActive(run.status))
    return (
      can("developer") && (
        <Button pending={cancel.isPending} disabled={run.cancel_requested} onClick={() => cancel.mutate()}>
          {run.cancel_requested ? "Cancelling" : "Cancel run"}
        </Button>
      )
    );
  return (
    <>
      <Menu
        trigger={
          <Button>
            Export <ChevronDown />
          </Button>
        }
      >
        <MenuItem onSelect={() => download("json", "json")}>JSON report</MenuItem>
        <MenuItem onSelect={() => download("csv", "csv")}>CSV, one row per case</MenuItem>
        <MenuItem onSelect={() => download("junit", "xml")}>JUnit XML for CI</MenuItem>
      </Menu>
      {can("developer") && (
        <>
          <Confirm
            title="Delete this run?"
            description="Its results, comparisons and findings are deleted too."
            action="Delete run"
            onConfirm={() => remove.mutate()}
          >
            <Button>Delete</Button>
          </Confirm>
          {run.status === "completed" && !security && (
            <Button pending={baseline.isPending} onClick={() => baseline.mutate()}>
              {isBaseline ? "Remove as baseline" : "Set as baseline"}
            </Button>
          )}
          {run.profile_id && (
            <Button variant="primary" pending={again.isPending} onClick={() => again.mutate()}>
              Run again
            </Button>
          )}
        </>
      )}
    </>
  );
}

export function RunProgress({ run }: { run: RunDetail }) {
  return (
    <div className="space-y-2">
      {run.strip ? (
        <CaseStrip strip={run.strip} large />
      ) : (
        <progress className="w-full" max={run.total_cases} value={run.completed_cases} />
      )}
      <div className="flex flex-wrap justify-between gap-3">
        <span role="status" className="text-[13px] text-ink-2">
          {isActive(run.status)
            ? run.status === "queued"
              ? "Waiting for a worker"
              : `${run.completed_cases} of ${run.total_cases} cases done`
            : `${run.passed_cases} passed, ${run.failed_cases} failed, ${run.error_cases} with errors, ${run.skipped_cases} not scored`}
        </span>
        <StripLegend />
      </div>
    </div>
  );
}

const OPERATORS: Record<string, string> = { ">=": "At least", "<=": "At most", "==": "Exactly" };

export function GateTable({ run }: { run: RunDetail }) {
  const gates = run.gate_results as unknown as GateResult[];
  if (gates.length === 0) return <p className="text-ink-2">This run has no release gates.</p>;
  return (
    <Table>
      <thead>
        <tr>
          <th scope="col">Gate</th>
          <th scope="col">Required</th>
          <th scope="col">Actual</th>
          <th scope="col">Result</th>
        </tr>
      </thead>
      <tbody>
        {gates.map((gate, index) => (
          <tr key={index}>
            <td className="font-medium">{gate.label}</td>
            <td>
              {OPERATORS[gate.operator]} {formatNumber(gate.value, 4)}
            </td>
            <td>{gate.actual === null ? gate.note : formatNumber(gate.actual, 4)}</td>
            <td>
              <StatusBadge status={gate.passed ? "passed" : gate.blocking ? "failed" : "warning"} />
            </td>
          </tr>
        ))}
      </tbody>
    </Table>
  );
}

export function MetricTable({ run, onFilter }: { run: RunDetail; onFilter?: (metric: string) => void }) {
  const metrics = (run.summary.metrics ?? []) as MetricAggregate[];
  return (
    <Table>
      <thead>
        <tr>
          <th scope="col">Metric</th>
          <th scope="col">Average</th>
          <th scope="col">Threshold</th>
          <th scope="col">Passed</th>
          <th scope="col">Failed</th>
          <th scope="col">Not scored</th>
          <th scope="col">Scored by</th>
        </tr>
      </thead>
      <tbody>
        {metrics.map((metric) => (
          <tr key={metric.key}>
            <td>
              <span className="font-medium">{metric.name}</span>
              {!metric.required && <span className="text-ink-3"> (informational)</span>}
            </td>
            <td>
              <ScoreMeter score={metric.mean} />
            </td>
            <td>{formatScore(metric.threshold)}</td>
            <td>{metric.passed}</td>
            <td>
              {metric.failed > 0 && onFilter ? (
                <button
                  type="button"
                  aria-label={`Show the ${metric.failed} cases that failed ${metric.name}`}
                  className="text-accent hover:underline"
                  onClick={() => onFilter(metric.key)}
                >
                  {metric.failed}
                </button>
              ) : (
                metric.failed
              )}
            </td>
            <td>{metric.not_applicable + metric.errors}</td>
            <td>{METHOD_LABELS[metric.method] ?? metric.method}</td>
          </tr>
        ))}
      </tbody>
    </Table>
  );
}

interface FrozenConfig {
  judge: { model: string } | null;
  execution: { concurrency: number; timeout_seconds: number; max_retries: number };
}

export function RunFacts({ run }: { run: RunDetail }) {
  const config = run.config as unknown as FrozenConfig;
  const source = run.source as Record<string, string | number | undefined>;
  return (
    <DefinitionList
      items={[
        ["Provider", label(run.provider)],
        ["Model", run.model],
        ["Version", run.version_label ?? "None"],
        ["Environment", humanize(run.environment)],
        ["Dataset", `${run.dataset_name}, snapshot ${run.dataset_version_number}`],
        ["Started by", run.trigger === "manual" ? "A person" : label(run.trigger)],
        ["Judge", config.judge?.model ?? "None, rules only"],
        ...(run.judge_input_tokens + run.judge_output_tokens > 0
          ? ([["Judge tokens", formatNumber(run.judge_input_tokens + run.judge_output_tokens)]] as [
              string,
              string,
            ][])
          : []),
        [
          "Execution",
          `${config.execution.concurrency} at once, ${config.execution.timeout_seconds} s timeout, ${config.execution.max_retries} retries`,
        ],
        ...(source.repository
          ? ([
              ["Repository", String(source.repository)],
              ["Commit", String(source.commit_sha ?? "").slice(0, 10) || "Not recorded"],
              ["Branch", String(source.branch ?? "Not recorded")],
            ] as [string, string][])
          : []),
        ...(typeof source.build_url === "string" && source.build_url.startsWith("https://")
          ? ([
              [
                "Build",
                <Link
                  key="build"
                  href={source.build_url}
                  rel="noreferrer"
                  className="text-accent hover:underline"
                >
                  Open the CI build
                </Link>,
              ],
            ] as [string, React.ReactNode][])
          : []),
        ["Finished", <Time key="finished" iso={run.finished_at} />],
        ...(run.trace_id ? ([["Trace id", run.trace_id]] as [string, string][]) : []),
      ]}
    />
  );
}
