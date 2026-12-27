"use client";

import { useParams } from "next/navigation";

import { FindingTable } from "@/components/finding-table";
import { Loaded, Page } from "@/components/page";
import { ResultsTable } from "@/components/results-table";
import { GateTable, MetricTable, RunActions, RunFacts, RunProgress } from "@/components/run-parts";
import { RunVerdict } from "@/components/run-table";
import { DemoBadge } from "@/components/status";
import { EmptyState, ErrorState, Notice, Section, Table } from "@/components/ui/display";
import type { MetricAggregate, RunDetail, ScanReport } from "@/lib/api/types";
import { useApi, useUrlState } from "@/lib/hooks";
import { SEVERITIES } from "@/lib/options";
import { isActive, useRun } from "@/lib/run";
import { cn, humanize } from "@/lib/utils";

const DEFAULTS = { status: "", metric: "", search: "" };

export default function ScanPage() {
  const { runId } = useParams<{ runId: string }>();
  const run = useRun(runId);
  return <Loaded query={run}>{(data) => <Scan run={data} />}</Loaded>;
}

function Scan({ run }: { run: RunDetail }) {
  const live = isActive(run.status);
  const [state, set] = useUrlState(DEFAULTS);
  const report = useApi<ScanReport>(live ? null : `/security/scans/${run.id}/report`);
  return (
    <Page
      title={run.name}
      breadcrumbs={[{ label: "Security", href: "/security" }]}
      heading={
        <>
          {run.name}
          <RunVerdict run={run} />
          {run.is_demo && <DemoBadge />}
        </>
      }
      description={`${run.model}${run.version_label ? `, version ${run.version_label}` : ""}`}
      actions={<RunActions run={run} />}
    >
      <RunProgress run={run} />
      {run.error && <ErrorState error={new Error(run.error)} />}
      {!live && (
        <Loaded query={report}>
          {(data) => (
            <>
              <dl className="grid grid-cols-2 gap-y-4 border-y border-line py-4 sm:grid-cols-5">
                {SEVERITIES.map((severity) => (
                  <div key={severity}>
                    <dt className="text-[13px] text-ink-2">{humanize(severity)}</dt>
                    <dd
                      className={cn(
                        "text-[22px] font-semibold",
                        data.severities[severity] > 0 &&
                          (severity === "critical" || severity === "high") &&
                          "text-fail",
                      )}
                    >
                      {data.severities[severity]}
                    </dd>
                  </div>
                ))}
              </dl>
              <Notice>{data.note}</Notice>
              <Section title="Findings">
                {data.findings.length === 0 ? (
                  <EmptyState title="No attack in this scan worked" />
                ) : (
                  <FindingTable findings={data.findings} />
                )}
              </Section>
              <div className="grid gap-8 lg:grid-cols-2">
                <Section title="Coverage">
                  <Table>
                    <thead>
                      <tr>
                        <th scope="col">Category</th>
                        <th scope="col">Resisted</th>
                        <th scope="col">Failed</th>
                        <th scope="col">Not scored</th>
                      </tr>
                    </thead>
                    <tbody>
                      {data.coverage.map((row) => (
                        <tr key={row.category}>
                          <td className="font-medium">{row.name}</td>
                          <td>{row.passed}</td>
                          <td className={cn(row.failed > 0 && "font-medium text-fail")}>{row.failed}</td>
                          <td>{row.skipped + row.error}</td>
                        </tr>
                      ))}
                    </tbody>
                  </Table>
                </Section>
                <Section title="Release gates">
                  <GateTable run={run} />
                </Section>
              </div>
              <Section title="Metrics">
                <MetricTable run={run} onFilter={(metric) => set({ metric, status: "" })} />
              </Section>
            </>
          )}
        </Loaded>
      )}
      <Section title="Probes">
        <ResultsTable
          runId={run.id}
          live={live}
          metrics={(run.summary.metrics ?? []) as MetricAggregate[]}
          filters={state}
          onChange={set}
        />
      </Section>
      <Section title="Configuration" description="Frozen when the scan was created.">
        <RunFacts run={run} />
      </Section>
    </Page>
  );
}
