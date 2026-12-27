"use client";

import { COLORS, ScoreMeter, StatRow, StatTile, TimeChart } from "@/components/charts";
import { DaysFilter, FilterBar, FilterSelect, ProjectFilter } from "@/components/filters";
import { Loaded, Page } from "@/components/page";
import { METHOD_LABELS } from "@/components/profile-builder";
import { StatusBadge } from "@/components/status";
import { DefinitionList, EmptyState, Section, Table, Time } from "@/components/ui/display";
import type { Analytics, Breakdown, SystemStatus } from "@/lib/api/types";
import { useApi, useUrlState } from "@/lib/hooks";
import {
  formatCompact,
  formatCost,
  formatDuration,
  formatNumber,
  formatPercent,
  formatScore,
  humanize,
  label,
} from "@/lib/utils";

const DEFAULTS = { days: "30", project: "", environment: "", provider: "", model: "", kind: "" };
const named = (values: string[]) => values.map((value) => ({ value, label: value }));

export default function AnalyticsPage() {
  const [state, set] = useUrlState(DEFAULTS);
  const analytics = useApi<Analytics>("/analytics", {
    days: state.days,
    project_id: state.project,
    environment: state.environment,
    provider: state.provider,
    model: state.model,
    kind: state.kind,
  });
  const options = analytics.data?.options;
  return (
    <Page
      title="Analytics"
      description="Quality, latency, tokens and cost of finished runs, and the health of this installation."
    >
      <FilterBar>
        <DaysFilter value={state.days} onChange={(days) => set({ days })} />
        <ProjectFilter value={state.project} onChange={(project) => set({ project })} />
        <FilterSelect
          label="Environment"
          all="All environments"
          value={state.environment}
          onChange={(environment) => set({ environment })}
          options={options?.environment ?? []}
        />
        <FilterSelect
          label="Provider"
          all="All providers"
          value={state.provider}
          onChange={(provider) => set({ provider })}
          options={options?.provider ?? []}
        />
        <FilterSelect
          label="Model"
          all="All models"
          value={state.model}
          onChange={(model) => set({ model })}
          options={named(options?.model ?? [])}
        />
        <FilterSelect
          label="Evaluation type"
          all="All types"
          value={state.kind}
          onChange={(kind) => set({ kind })}
          options={["quality", "security"]}
        />
      </FilterBar>
      <Loaded query={analytics}>{(data) => <Charts data={data} />}</Loaded>
      <SystemHealth />
    </Page>
  );
}

function Charts({ data }: { data: Analytics }) {
  const { totals } = data;
  if (totals.runs === 0)
    return <EmptyState title="No runs match">Choose a longer period or fewer filters.</EmptyState>;
  const daily = data.daily as never;
  return (
    <div className="space-y-8">
      <StatRow>
        <StatTile label="Runs" value={formatNumber(totals.runs)} />
        <StatTile label="Cases" value={formatNumber(totals.cases)} />
        <StatTile label="Pass rate" value={formatPercent(totals.pass_rate)} />
        <StatTile label="Average score" value={formatScore(totals.average_score)} />
        <StatTile label="Average latency" value={formatDuration(totals.latency_avg_ms)} />
        <StatTile label="Tokens" value={formatCompact(totals.tokens)} />
        <StatTile label="Estimated cost" value={formatCost(totals.cost_usd)} />
      </StatRow>
      <div className="grid gap-4 lg:grid-cols-2">
        <TimeChart
          title="Average score"
          data={daily}
          series={[{ key: "score", name: "Score", color: COLORS.blue }]}
          format={formatScore}
          domain={[0, 1]}
          empty="No scores in this period."
        />
        <TimeChart
          title="Latency per case"
          data={daily}
          series={[
            { key: "latency_avg_ms", name: "Average", color: COLORS.blue },
            { key: "latency_p95_ms", name: "P95", color: COLORS.orange },
          ]}
          format={formatDuration}
          empty="No latency in this period."
        />
        <TimeChart
          title="Tokens"
          kind="bar"
          data={daily}
          series={[{ key: "tokens", name: "Tokens", color: COLORS.blue }]}
          format={(value) => formatCompact(value)}
          empty="No tokens in this period."
        />
        <TimeChart
          title="Estimated cost"
          kind="bar"
          data={daily}
          series={[{ key: "cost_usd", name: "Cost", color: COLORS.blue }]}
          format={formatCost}
          empty="No priced runs in this period."
        />
      </div>
      <Section title="By model">
        <BreakdownTable rows={data.by_model} name="Model" />
      </Section>
      <div className="grid gap-8 lg:grid-cols-2">
        <Section title="By provider">
          <BreakdownTable rows={data.by_provider} name="Provider" format={label} short />
        </Section>
        <Section title="By environment">
          <BreakdownTable rows={data.by_environment} name="Environment" format={humanize} short />
        </Section>
      </div>
      <div className="grid gap-8 lg:grid-cols-[3fr_2fr]">
        <Section title="Metrics">
          <Table>
            <thead>
              <tr>
                <th scope="col">Metric</th>
                <th scope="col">Average</th>
                <th scope="col">Scored</th>
                <th scope="col">Failed</th>
                <th scope="col">Scored by</th>
              </tr>
            </thead>
            <tbody>
              {data.metrics.map((metric) => (
                <tr key={`${metric.key}-${metric.method}`}>
                  <td className="font-medium">{metric.name}</td>
                  <td>
                    <ScoreMeter score={metric.mean} />
                  </td>
                  <td>{formatNumber(metric.scored)}</td>
                  <td>{formatNumber(metric.failed)}</td>
                  <td>{METHOD_LABELS[metric.method] ?? metric.method}</td>
                </tr>
              ))}
            </tbody>
          </Table>
        </Section>
        <Section title="Why cases failed">
          {data.failure_categories.length === 0 ? (
            <p className="text-ink-2">No failed cases.</p>
          ) : (
            <Causes rows={data.failure_categories} />
          )}
        </Section>
      </div>
    </div>
  );
}

function Causes({ rows }: { rows: Analytics["failure_categories"] }) {
  const most = Math.max(...rows.map((row) => row.count));
  return (
    <ul className="space-y-3 rounded-lg border border-line p-4">
      {rows.map((row) => (
        <li key={row.key} className="text-[13px]">
          <span className="flex justify-between">
            {row.label}
            <span>{formatNumber(row.count)}</span>
          </span>
          <span
            aria-hidden
            className="mt-1 block h-2 rounded-r bg-[var(--chart-1)]"
            style={{ width: `${(row.count / most) * 100}%` }}
          />
        </li>
      ))}
    </ul>
  );
}

function BreakdownTable({
  rows,
  name,
  format = (value) => value,
  short,
}: {
  rows: Breakdown[];
  name: string;
  format?: (value: string) => string;
  short?: boolean;
}) {
  return (
    <Table>
      <thead>
        <tr>
          <th scope="col">{name}</th>
          <th scope="col">Runs</th>
          <th scope="col">Pass rate</th>
          <th scope="col">Score</th>
          <th scope="col">Latency</th>
          {!short && <th scope="col">Tokens</th>}
          {!short && <th scope="col">Cost</th>}
        </tr>
      </thead>
      <tbody>
        {rows.map((row) => (
          <tr key={row.label}>
            <td className="font-medium">{format(row.label)}</td>
            <td>{formatNumber(row.runs)}</td>
            <td>{formatPercent(row.cases ? row.passed / row.cases : null)}</td>
            <td>{formatScore(row.score)}</td>
            <td>{formatDuration(row.latency_avg_ms)}</td>
            {!short && <td>{formatNumber(row.tokens)}</td>}
            {!short && <td>{formatCost(row.cost_usd)}</td>}
          </tr>
        ))}
      </tbody>
    </Table>
  );
}

function SystemHealth() {
  const status = useApi<SystemStatus>("/system/status", {}, { refetchInterval: 15_000 });
  return (
    <Section title="System health" description="Now, without the filters above.">
      <Loaded query={status}>
        {(data) => (
          <div className="grid gap-8 lg:grid-cols-2">
            <DefinitionList
              items={[
                ["Worker", <StatusBadge key="worker" status={data.worker.status} />],
                ["Last heartbeat", <Time key="seen" iso={data.worker.last_seen} />],
                ["Jobs waiting", data.worker.queue_depth ?? "Unknown"],
                ["Active runs", `${data.active_runs.running} running, ${data.active_runs.queued} queued`],
                ["Cases finished in the last hour", formatNumber(data.throughput.cases_last_hour)],
                ["Cases finished in the last day", formatNumber(data.throughput.cases_last_day)],
                [
                  "Failed webhook deliveries in the last day",
                  formatNumber(data.failed_webhook_deliveries_last_day),
                ],
              ]}
            />
            {data.connections.length === 0 ? (
              <p className="text-ink-2">No providers or integrations are connected.</p>
            ) : (
              <Table>
                <thead>
                  <tr>
                    <th scope="col">Connection</th>
                    <th scope="col">Status</th>
                    <th scope="col">Last tested</th>
                  </tr>
                </thead>
                <tbody>
                  {data.connections.map((connection) => (
                    <tr key={connection.name + connection.kind}>
                      <td className="font-medium">{connection.name}</td>
                      <td>
                        <StatusBadge status={connection.status} />
                      </td>
                      <td className="text-ink-2">
                        <Time iso={connection.last_checked_at} />
                      </td>
                    </tr>
                  ))}
                </tbody>
              </Table>
            )}
          </div>
        )}
      </Loaded>
    </Section>
  );
}
