"use client";

import Link from "next/link";
import { useParams, useRouter } from "next/navigation";

import { ScoreMeter } from "@/components/charts";
import { Loaded, Page } from "@/components/page";
import { PairedDifference, VerdictBadge } from "@/components/paired";
import { SideBySide } from "@/components/side-by-side";
import { CaseStrip, DemoBadge, StatusBadge, StripLegend } from "@/components/status";
import { Button } from "@/components/ui/button";
import { Confirm } from "@/components/ui/dialog";
import { InfoTip, Section, Table } from "@/components/ui/display";
import { api } from "@/lib/api/client";
import type { ExperimentOut, MetricAggregate, VariantOut, VersusControl } from "@/lib/api/types";
import { useAction, useApi } from "@/lib/hooks";
import { useSession } from "@/lib/session";
import { formatCost, formatDuration, formatPercent, formatScore, plural } from "@/lib/utils";

export default function ExperimentPage() {
  const { id } = useParams<{ id: string }>();
  const experiment = useApi<ExperimentOut>(
    `/experiments/${id}`,
    {},
    { refetchInterval: (query) => (query.state.data?.status === "running" ? 1500 : false) },
  );
  return <Loaded query={experiment}>{(data) => <Experiment experiment={data} />}</Loaded>;
}

const versus = (variant: VariantOut) => variant.versus_control as VersusControl | null;

function Experiment({ experiment }: { experiment: ExperimentOut }) {
  const router = useRouter();
  const { can } = useSession();
  const { variants } = experiment;
  const remove = useAction(() => api.delete(`/experiments/${experiment.id}`), {
    success: "Experiment deleted.",
    onSuccess: () => router.push("/experiments"),
  });
  const running = experiment.status === "running";
  const control = variants[0];
  const metricKeys = new Map(
    variants.flatMap((variant) =>
      (variant.metrics as unknown as MetricAggregate[]).map((m) => [m.key, m.name] as const),
    ),
  );
  return (
    <Page
      title={experiment.name}
      breadcrumbs={[{ label: "Experiments", href: "/experiments" }]}
      heading={
        <>
          {experiment.name}
          <StatusBadge status={experiment.status} />
          {experiment.is_demo && <DemoBadge />}
        </>
      }
      description={
        <>
          {experiment.hypothesis && <p>{experiment.hypothesis}</p>}
          <p>
            {plural(experiment.case_count, "case")} from {experiment.dataset_name}, snapshot{" "}
            {experiment.dataset_version_number}
          </p>
        </>
      }
      actions={
        can("developer") &&
        !running && (
          <Confirm
            title="Delete this experiment?"
            description="Its runs stay in the evaluation history."
            action="Delete experiment"
            onConfirm={() => remove.mutate()}
          >
            <Button>Delete</Button>
          </Confirm>
        )
      }
    >
      <Section title="Variants" actions={<StripLegend />}>
        <Table>
          <thead>
            <tr>
              <th scope="col">Variant</th>
              <th scope="col">Cases</th>
              <th scope="col">Pass rate</th>
              <th scope="col">Score</th>
              <th scope="col">P95 latency</th>
              <th scope="col">Cost</th>
            </tr>
          </thead>
          <tbody>
            {variants.map((variant) => (
              <tr key={variant.id}>
                <td>
                  <Link href={`/evaluations/${variant.run.id}`} className="font-medium hover:underline">
                    {variant.label}
                  </Link>
                  <span className="block text-xs text-ink-3">
                    {variant.run.model}
                    {variant.run.version_label && `, version ${variant.run.version_label}`}
                    {variant === control && ", control"}
                  </span>
                </td>
                <td>
                  <CaseStrip strip={variant.run.strip} className="w-56" />
                </td>
                <td>{formatPercent(variant.run.pass_rate)}</td>
                <td>{formatScore(variant.run.score)}</td>
                <td>{formatDuration(variant.run.latency_p95_ms)}</td>
                <td>{formatCost(variant.run.cost_usd)}</td>
              </tr>
            ))}
          </tbody>
        </Table>
      </Section>

      {variants.some((variant) => versus(variant)) && (
        <Section
          title={`Compared with ${control?.label}`}
          description="Differences are paired: each case is compared with itself. The interval is only computed for 20 or more shared cases."
        >
          <Table>
            <thead>
              <tr>
                <th scope="col">Variant</th>
                <th scope="col">Score difference</th>
                <th scope="col">Conclusion</th>
                <th scope="col">Newly failing</th>
                <th scope="col">Newly passing</th>
                <th scope="col">
                  Chance result?{" "}
                  <InfoTip label="About this test">
                    Exact McNemar test on the cases whose result changed. A small p-value means the change is
                    unlikely to be chance.
                  </InfoTip>
                </th>
              </tr>
            </thead>
            <tbody>
              {variants.map((variant) => {
                const result = versus(variant);
                if (!result) return null;
                return (
                  <tr key={variant.id}>
                    <td className="font-medium">{variant.label}</td>
                    <td>
                      <PairedDifference paired={result.score} />
                    </td>
                    <td>
                      <VerdictBadge verdict={result.score.verdict} />
                    </td>
                    <td>{result.newly_failed}</td>
                    <td>{result.newly_passed}</td>
                    <td>p = {result.flip_p_value.toFixed(3)}</td>
                  </tr>
                );
              })}
            </tbody>
          </Table>
        </Section>
      )}

      {metricKeys.size > 0 && (
        <Section title="Average by metric">
          <Table>
            <thead>
              <tr>
                <th scope="col">Metric</th>
                {variants.map((variant) => (
                  <th key={variant.id} scope="col">
                    {variant.label}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {[...metricKeys].map(([key, name]) => (
                <tr key={key}>
                  <td className="font-medium">{name}</td>
                  {variants.map((variant) => (
                    <td key={variant.id}>
                      <ScoreMeter
                        score={
                          (variant.metrics as unknown as MetricAggregate[]).find((m) => m.key === key)
                            ?.mean ?? null
                        }
                      />
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </Table>
        </Section>
      )}

      {!running && (
        <Section title="Outputs side by side">
          <SideBySide runs={variants.map((variant) => ({ id: variant.run.id, label: variant.label }))} />
        </Section>
      )}
    </Page>
  );
}
