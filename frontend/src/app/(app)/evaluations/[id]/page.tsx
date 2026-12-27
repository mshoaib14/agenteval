"use client";

import { useParams, useRouter } from "next/navigation";
import { useEffect } from "react";

import { StatRow, StatTile } from "@/components/charts";
import { Loaded, Page } from "@/components/page";
import { ResultsTable } from "@/components/results-table";
import { GateTable, MetricTable, RunActions, RunFacts, RunProgress } from "@/components/run-parts";
import { RunVerdict } from "@/components/run-table";
import { DemoBadge } from "@/components/status";
import { ErrorState, Section, TextLink } from "@/components/ui/display";
import type { ComparisonListItem, MetricAggregate, Page as PageOf, RunDetail } from "@/lib/api/types";
import { useApi, useUrlState } from "@/lib/hooks";
import { isActive, useRun } from "@/lib/run";
import { formatCost, formatDuration, formatNumber, formatPercent, formatScore } from "@/lib/utils";

const DEFAULTS = { status: "", metric: "", search: "" };

export default function RunPage() {
  const { id } = useParams<{ id: string }>();
  const run = useRun(id);
  return <Loaded query={run}>{(data) => <Run run={data} />}</Loaded>;
}

function Run({ run }: { run: RunDetail }) {
  const router = useRouter();
  const [state, set] = useUrlState(DEFAULTS);
  const live = isActive(run.status);
  const comparisons = useApi<PageOf<ComparisonListItem>>(live ? null : "/comparisons", {
    candidate_run_id: run.id,
  });
  const comparison = comparisons.data?.items[0];
  useEffect(() => {
    if (run.kind === "security") router.replace(`/security/${run.id}`);
  }, [run.kind, run.id, router]);

  return (
    <Page
      title={run.name}
      breadcrumbs={[{ label: "Evaluations", href: "/evaluations" }]}
      heading={
        <>
          {run.name}
          <RunVerdict run={run} />
          {run.is_demo && <DemoBadge />}
        </>
      }
      description={`${run.model}${run.version_label ? `, version ${run.version_label}` : ""}, on ${run.dataset_name}`}
      actions={<RunActions run={run} />}
    >
      <RunProgress run={run} />
      {run.error && <ErrorState error={new Error(run.error)} />}
      {!live && (
        <StatRow>
          <StatTile label="Pass rate" value={formatPercent(run.pass_rate)} />
          <StatTile label="Average score" value={formatScore(run.score)} />
          <StatTile label="P95 latency" value={formatDuration(run.latency_p95_ms)} />
          <StatTile label="Average latency" value={formatDuration(run.latency_avg_ms)} />
          <StatTile
            label="Tokens"
            value={formatNumber(run.input_tokens + run.output_tokens)}
            note={`${formatNumber(run.input_tokens)} in, ${formatNumber(run.output_tokens)} out`}
          />
          <StatTile
            label="Estimated cost"
            value={formatCost(run.cost_usd)}
            note={
              run.provider === "reference"
                ? "Simulated prices"
                : run.cost_usd === null
                  ? "No price known"
                  : undefined
            }
          />
        </StatRow>
      )}
      {comparison && (
        <Section title="Compared with the baseline">
          <p className="max-w-3xl">
            {comparison.explanation}{" "}
            <TextLink href={`/regressions/${comparison.id}`}>Open the comparison</TextLink>
          </p>
        </Section>
      )}
      {!live && (
        <div className="grid gap-8 xl:grid-cols-[3fr_2fr]">
          <Section title="Metrics">
            <MetricTable run={run} onFilter={(metric) => set({ metric, status: "" })} />
          </Section>
          <Section title="Release gates">
            <GateTable run={run} />
          </Section>
        </div>
      )}
      <Section title="Cases">
        <ResultsTable
          runId={run.id}
          live={live}
          metrics={(run.summary.metrics ?? []) as MetricAggregate[]}
          filters={state}
          onChange={set}
        />
      </Section>
      <Section title="Configuration" description="Frozen when the run was created.">
        <RunFacts run={run} />
      </Section>
    </Page>
  );
}
