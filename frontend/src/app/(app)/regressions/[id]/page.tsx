"use client";

import Link from "next/link";
import { useParams } from "next/navigation";

import { Loaded, Page } from "@/components/page";
import { PairedDifference, RelativeChange, VerdictBadge } from "@/components/paired";
import { SideBySide } from "@/components/side-by-side";
import { CaseStrip, DemoBadge, StatusBadge, StripLegend } from "@/components/status";
import { InfoTip, Section, Table, TextLink } from "@/components/ui/display";
import type {
  ComparisonOut,
  ComparisonSummary,
  Pair,
  RegressionThresholds,
  RunSummary,
} from "@/lib/api/types";
import { useApi } from "@/lib/hooks";
import { cn, formatCost, formatDuration, formatPercent, formatScore } from "@/lib/utils";

const TITLES: Record<string, string> = {
  passed: "Safe to release",
  warning: "Review before release",
  failed: "Do not release",
};

export default function RegressionPage() {
  const { id } = useParams<{ id: string }>();
  const comparison = useApi<ComparisonOut>(`/comparisons/${id}`);
  return <Loaded query={comparison}>{(data) => <Comparison comparison={data} />}</Loaded>;
}

function Comparison({ comparison }: { comparison: ComparisonOut }) {
  const summary = comparison.summary as unknown as ComparisonSummary;
  const limits = comparison.thresholds as unknown as Required<RegressionThresholds>;
  const { baseline_run: baseline, candidate_run: candidate } = comparison;
  return (
    <Page
      title={`${candidate.name} ${candidate.version_label ?? ""}`.trim()}
      breadcrumbs={[{ label: "Regressions", href: "/regressions" }]}
      heading={
        <>
          {TITLES[comparison.decision]}
          <StatusBadge status={comparison.decision} />
          {comparison.is_demo && <DemoBadge />}
        </>
      }
      // The heading already gives the verdict that the explanation starts with.
      description={comparison.explanation.replace(/^(Do not release|Review before releasing)\. /, "")}
    >
      <Section
        title="Case by case"
        description={`Both runs over the same ${summary.shared_cases} cases, in the same order.`}
        actions={<StripLegend />}
      >
        <div className="space-y-4 rounded-lg border border-line p-4">
          <RunStrip title="Baseline" run={baseline} />
          <RunStrip title="New run" run={candidate} />
        </div>
      </Section>

      <Section title="Findings">
        {comparison.findings.length === 0 ? (
          <p className="text-ink-2">Nothing got worse beyond the project’s limits.</p>
        ) : (
          <Table>
            <thead>
              <tr>
                <th scope="col">Effect</th>
                <th scope="col">What changed</th>
                <th scope="col">Outputs</th>
              </tr>
            </thead>
            <tbody>
              {comparison.findings.map((finding) => (
                <tr key={finding.id}>
                  <td>
                    <StatusBadge
                      status={finding.level}
                      label={
                        finding.level === "failed"
                          ? "Blocks"
                          : finding.level === "warning"
                            ? "Warns"
                            : undefined
                      }
                    />
                  </td>
                  <td>
                    {finding.case_name && <span className="block font-medium">{finding.case_name}</span>}
                    <span className={cn(finding.case_name && "text-ink-2")}>{finding.message}</span>
                  </td>
                  <td className="whitespace-nowrap">
                    <span className="flex gap-3">
                      {finding.baseline_result_id && (
                        <TextLink href={`/evaluations/${baseline.id}/cases/${finding.baseline_result_id}`}>
                          Before
                        </TextLink>
                      )}
                      {finding.candidate_result_id && (
                        <TextLink href={`/evaluations/${candidate.id}/cases/${finding.candidate_result_id}`}>
                          After
                        </TextLink>
                      )}
                    </span>
                  </td>
                </tr>
              ))}
            </tbody>
          </Table>
        )}
      </Section>

      <Section
        title="Measures"
        description="Limits apply to the observed change. The conclusion says whether the data is strong enough to rule out chance."
      >
        <Table>
          <thead>
            <tr>
              <th scope="col">Measure</th>
              <th scope="col">Baseline</th>
              <th scope="col">New run</th>
              <th scope="col">Change per case</th>
              <th scope="col">
                Conclusion{" "}
                <InfoTip label="About the conclusion">
                  Based on a 95% bootstrap interval of paired differences. It needs at least 20 shared cases.
                </InfoTip>
              </th>
            </tr>
          </thead>
          <tbody>
            {[
              { key: "score", name: "Overall score", comparable: true, ...summary.score },
              ...summary.metrics,
            ].map((metric) => (
              <tr key={metric.key}>
                <td className="font-medium">{metric.name}</td>
                <td>{formatScore(metric.baseline)}</td>
                <td>{formatScore(metric.candidate)}</td>
                <td>
                  <PairedDifference paired={metric} />
                </td>
                <td>
                  {metric.comparable ? (
                    <VerdictBadge verdict={metric.verdict} />
                  ) : (
                    <span className="text-ink-2">Scored by different methods</span>
                  )}
                </td>
              </tr>
            ))}
            <Plain name="Pass rate" pair={summary.pass_rate} format={formatPercent} />
            <Plain name="Average latency" pair={summary.latency_avg_ms} format={formatDuration} relative />
            <Plain name="P95 latency" pair={summary.latency_p95_ms} format={formatDuration} relative />
            <Plain name="Estimated cost" pair={summary.cost_usd} format={formatCost} relative />
          </tbody>
        </Table>
        <p className="text-[13px] text-ink-2">
          {summary.newly_failed} newly failing and {summary.newly_passed} newly passing (exact McNemar test, p
          = {summary.flip_p_value.toFixed(3)}). Limits used: score drop {limits.max_score_drop}, metric drop{" "}
          {limits.max_metric_drop}, new failures {limits.max_new_failures}.{" "}
          <TextLink href={`/projects/${comparison.project_id}?tab=thresholds`}>Change the limits</TextLink>
        </p>
      </Section>

      <Section title="Outputs side by side">
        <SideBySide
          runs={[
            { id: baseline.id, label: "Baseline" },
            { id: candidate.id, label: "New run" },
          ]}
        />
      </Section>
    </Page>
  );
}

function RunStrip({ title, run }: { title: string; run: RunSummary }) {
  return (
    <div className="grid items-end gap-x-6 gap-y-1 sm:grid-cols-[220px_1fr_auto]">
      <div>
        <Link href={`/evaluations/${run.id}`} className="font-medium hover:underline">
          {title}
        </Link>
        <span className="block text-xs text-ink-3">
          {[run.version_label, run.model].filter(Boolean).join(", ")}
        </span>
      </div>
      <CaseStrip strip={run.strip} large />
      <span className="text-[13px] text-ink-2">
        {run.passed_cases} of {run.total_cases} passed
      </span>
    </div>
  );
}

function Plain({
  name,
  pair,
  format,
  relative,
}: {
  name: string;
  pair: Pair;
  format: (value: number | null) => string;
  relative?: boolean;
}) {
  return (
    <tr>
      <td className="font-medium">{name}</td>
      <td>{format(pair.baseline)}</td>
      <td>{format(pair.candidate)}</td>
      <td>{relative && <RelativeChange {...pair} />}</td>
      <td />
    </tr>
  );
}
