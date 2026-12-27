"use client";

import { FilterBar, FilterSelect, ProjectFilter } from "@/components/filters";
import { Loaded, Page } from "@/components/page";
import { DemoBadge, StatusBadge } from "@/components/status";
import { EmptyState, Pagination, RowLink, Table, TextLink, Time } from "@/components/ui/display";
import type { ComparisonListItem, Page as PageOf, RunSummary } from "@/lib/api/types";
import { useApi, useUrlState } from "@/lib/hooks";
import { PAGE_SIZE } from "@/lib/options";
import { formatScore } from "@/lib/utils";

const DEFAULTS = { project: "", decision: "" };

const describe = (run: RunSummary) => [run.version_label, run.model].filter(Boolean).join(", ");

export default function RegressionsPage() {
  const [state, set] = useUrlState(DEFAULTS);
  const comparisons = useApi<PageOf<ComparisonListItem>>("/comparisons", {
    project_id: state.project,
    decision: state.decision,
    limit: PAGE_SIZE,
    offset: (state.page - 1) * PAGE_SIZE,
  });
  return (
    <Page
      title="Regressions"
      description="Each new run is compared with its project’s baseline. A comparison passes, warns or fails by the project’s regression limits."
    >
      <FilterBar>
        <ProjectFilter value={state.project} onChange={(project) => set({ project })} />
        <FilterSelect
          label="Decision"
          all="Any decision"
          value={state.decision}
          onChange={(decision) => set({ decision })}
          options={["passed", "warning", "failed"]}
        />
      </FilterBar>
      <Loaded query={comparisons}>
        {(data) =>
          data.total === 0 ? (
            <EmptyState title="No comparisons here">
              Set a finished run as the baseline of its project, or tick two runs under{" "}
              <TextLink href="/evaluations">Evaluations</TextLink> to compare them.
            </EmptyState>
          ) : (
            <div className="space-y-3">
              <Table>
                <thead>
                  <tr>
                    <th scope="col">Comparison</th>
                    <th scope="col">Decision</th>
                    <th scope="col">Baseline</th>
                    <th scope="col">New run</th>
                    <th scope="col">Findings</th>
                    <th scope="col">Compared</th>
                  </tr>
                </thead>
                <tbody>
                  {data.items.map((item) => (
                    <tr key={item.id}>
                      <td className="max-w-96">
                        <RowLink href={`/regressions/${item.id}`} className="block truncate">
                          {item.candidate_run.name}
                        </RowLink>
                        <span className="block truncate text-xs text-ink-3">{item.project_name}</span>
                      </td>
                      <td>
                        <span className="flex gap-1.5">
                          <StatusBadge status={item.decision} />
                          {item.is_demo && <DemoBadge />}
                        </span>
                      </td>
                      <td>
                        {formatScore(item.baseline_run.score)}
                        <span className="block text-xs text-ink-3">{describe(item.baseline_run)}</span>
                      </td>
                      <td>
                        {formatScore(item.candidate_run.score)}
                        <span className="block text-xs text-ink-3">{describe(item.candidate_run)}</span>
                      </td>
                      <td>{item.finding_count}</td>
                      <td className="text-ink-2">
                        <Time iso={item.created_at} />
                      </td>
                    </tr>
                  ))}
                </tbody>
              </Table>
              <Pagination
                total={data.total}
                limit={PAGE_SIZE}
                page={state.page}
                onPage={(page) => set({ page: String(page) })}
              />
            </div>
          )
        }
      </Loaded>
    </Page>
  );
}
