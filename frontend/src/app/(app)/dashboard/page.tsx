"use client";

import Link from "next/link";

import { COLORS, StatRow, StatTile, TimeChart } from "@/components/charts";
import { DaysFilter } from "@/components/filters";
import { Loaded, Page } from "@/components/page";
import { RunTable } from "@/components/run-table";
import { Button } from "@/components/ui/button";
import { EmptyState, Notice, Section, Table, TextLink, Time } from "@/components/ui/display";
import type { Dashboard } from "@/lib/api/types";
import { useApi, useUrlState } from "@/lib/hooks";
import { useSession } from "@/lib/session";
import {
  formatCompact,
  formatCost,
  formatDuration,
  formatNumber,
  formatPercent,
  formatScore,
  plural,
} from "@/lib/utils";

const DEFAULTS = { days: "30" };

export default function DashboardPage() {
  const { can } = useSession();
  const [state, set] = useUrlState(DEFAULTS);
  const dashboard = useApi<Dashboard>("/dashboard", { days: state.days });
  return (
    <Page
      title="Dashboard"
      actions={
        <>
          <DaysFilter value={state.days} onChange={(days) => set({ days })} />
          {can("developer") && (
            <Button asChild variant="primary">
              <Link href="/evaluations/new">New evaluation</Link>
            </Button>
          )}
        </>
      }
    >
      <Loaded query={dashboard}>
        {(data) =>
          data.projects === 0 && data.totals.runs === 0 ? (
            <Welcome />
          ) : (
            <Overview data={data} days={state.days} />
          )
        }
      </Loaded>
    </Page>
  );
}

function Welcome() {
  const { can } = useSession();
  return (
    <EmptyState
      title="Nothing to show yet"
      action={
        can("developer") && (
          <>
            <Button asChild variant="primary">
              <Link href="/projects?new=1">Create a project</Link>
            </Button>
            <Button asChild>
              <Link href="/datasets">Browse example datasets</Link>
            </Button>
          </>
        )
      }
    >
      Create a project, add a dataset and run your first evaluation. The built-in reference agent works
      without an API key, so you can try the whole flow first.
    </EmptyState>
  );
}

function Overview({ data, days }: { data: Dashboard; days: string }) {
  const { totals } = data;
  return (
    <div className="space-y-8">
      {totals.demo_runs > 0 && (
        <Notice>
          {totals.demo_runs === totals.runs ? "All" : plural(totals.demo_runs, "run")} of these results come
          from the demo data. They were scored by the real evaluation engine, but the tested agents are
          simulated.
        </Notice>
      )}
      <StatRow>
        <StatTile label="Projects" value={formatNumber(data.projects)} />
        <StatTile label="Evaluation runs" value={formatNumber(totals.runs)} />
        <StatTile label="Average score" value={formatScore(totals.average_score)} />
        <StatTile
          label="Pass rate"
          value={formatPercent(totals.pass_rate)}
          note={`${formatNumber(totals.passed_cases)} passed, ${formatNumber(totals.failed_cases + totals.error_cases)} did not`}
        />
        <StatTile
          label="Blocked releases"
          value={formatNumber(totals.regressions)}
          note="Failed regression checks"
          tone={totals.regressions ? "fail" : undefined}
        />
        <StatTile label="Tokens" value={formatCompact(totals.tokens)} />
        <StatTile
          label="Estimated cost"
          value={formatCost(totals.cost_usd)}
          note={
            totals.unpriced_runs ? `${plural(totals.unpriced_runs, "run")} without a known price` : undefined
          }
        />
        <StatTile label="Average latency" value={formatDuration(totals.latency_avg_ms)} />
      </StatRow>

      <div className="grid gap-4 lg:grid-cols-2">
        <TimeChart
          title="Pass rate"
          description="Share of scored cases that passed, by day"
          data={data.daily as never}
          series={[{ key: "pass_rate", name: "Pass rate", color: COLORS.blue }]}
          format={formatPercent}
          domain={[0, 1]}
          empty={`No finished runs in the last ${days} days.`}
        />
        <TimeChart
          title="Cases evaluated"
          description="By outcome and day"
          kind="bar"
          data={data.daily as never}
          series={[
            { key: "passed", name: "Passed", color: COLORS.pass },
            { key: "error", name: "Errors", color: COLORS.error },
            { key: "failed", name: "Failed", color: COLORS.fail },
          ]}
          format={(value) => formatNumber(value)}
          empty={`No cases in the last ${days} days.`}
        />
      </div>

      {data.recent_runs.length > 0 && (
        <Section title="Recent runs" actions={<TextLink href="/evaluations">All evaluations</TextLink>}>
          <RunTable runs={data.recent_runs} />
        </Section>
      )}

      <div className="grid gap-8 lg:grid-cols-[3fr_2fr]">
        <Section title="Recent failures">
          {data.recent_failures.length === 0 ? (
            <p className="text-ink-2">No failed cases in this period.</p>
          ) : (
            <Table>
              <thead>
                <tr>
                  <th scope="col">Case</th>
                  <th scope="col">Reason</th>
                  <th scope="col">When</th>
                </tr>
              </thead>
              <tbody>
                {data.recent_failures.map((failure) => (
                  <tr key={failure.id}>
                    <td className="max-w-80">
                      <Link
                        href={`/evaluations/${failure.run_id}/cases/${failure.id}`}
                        className="block truncate font-medium hover:underline"
                      >
                        {failure.case_name || failure.input}
                      </Link>
                      <span className="block truncate text-xs text-ink-3">{failure.run_name}</span>
                    </td>
                    <td>{failure.failure_label}</td>
                    <td className="text-ink-2">
                      <Time iso={failure.created_at} />
                    </td>
                  </tr>
                ))}
              </tbody>
            </Table>
          )}
        </Section>
        <Section title="Score by project" description="One bar per finished run, oldest first">
          <ul className="divide-y divide-line border-y border-line">
            {data.project_trends.map((project) => (
              <ProjectTrend key={project.id} project={project} />
            ))}
          </ul>
        </Section>
      </div>
    </div>
  );
}

function ProjectTrend({ project }: { project: Dashboard["project_trends"][number] }) {
  const scores = project.points.map((point) => point.score);
  const last = scores.at(-1);
  const previous = scores.at(-2);
  const change = last !== undefined && previous !== undefined ? last - previous : null;
  return (
    <li className="flex items-center gap-4 py-3">
      <div className="min-w-0 flex-1">
        <Link href={`/projects/${project.id}`} className="block truncate font-medium hover:underline">
          {project.name}
        </Link>
        <span className="text-xs text-ink-3">
          {formatScore(last)} now
          {change !== null &&
            Math.abs(change) >= 0.005 &&
            `, ${change > 0 ? "up" : "down"} ${Math.abs(change).toFixed(2)}`}
        </span>
      </div>
      <span
        role="img"
        aria-label={`Scores: ${scores.map((score) => score.toFixed(2)).join(", ")}`}
        className="flex h-8 w-36 items-end justify-end gap-0.5"
      >
        {scores.map((score, index) => (
          <span
            key={index}
            title={score.toFixed(2)}
            className="max-w-2 flex-1 rounded-t-[2px] bg-[var(--chart-1)]"
            style={{ height: `${Math.max(score * 100, 4)}%` }}
          />
        ))}
      </span>
    </li>
  );
}
