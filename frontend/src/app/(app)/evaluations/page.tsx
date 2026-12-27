"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { FilterBar, FilterSelect, ProjectFilter } from "@/components/filters";
import { Loaded, Page } from "@/components/page";
import { RunTable } from "@/components/run-table";
import { StripLegend } from "@/components/status";
import { Button } from "@/components/ui/button";
import { EmptyState, Pagination, SearchInput } from "@/components/ui/display";
import { Checkbox } from "@/components/ui/form";
import { api } from "@/lib/api/client";
import type { ComparisonOut, Page as PageOf, RunSummary } from "@/lib/api/types";
import { useAction, useApi, useUrlState } from "@/lib/hooks";
import { ENVIRONMENTS, PAGE_SIZE } from "@/lib/options";
import { useSession } from "@/lib/session";

const DEFAULTS = { search: "", project: "", status: "", environment: "" };
const STATUSES = ["queued", "running", "completed", "failed", "cancelled"];

export default function EvaluationsPage() {
  const router = useRouter();
  const { can } = useSession();
  const [state, set] = useUrlState(DEFAULTS);
  const [picked, setPicked] = useState<RunSummary[]>([]);
  const runs = useApi<PageOf<RunSummary>>(
    "/runs",
    {
      kind: "quality",
      search: state.search,
      project_id: state.project,
      status: state.status,
      environment: state.environment,
      limit: PAGE_SIZE,
      offset: (state.page - 1) * PAGE_SIZE,
    },
    {
      refetchInterval: (query) =>
        query.state.data?.items.some((run) => run.status === "queued" || run.status === "running")
          ? 2000
          : false,
    },
  );
  const compare = useAction(
    () => {
      // The older run is the baseline, whichever was ticked first.
      const [baseline, candidate] = [...picked].sort((a, b) => a.created_at.localeCompare(b.created_at));
      return api.post<ComparisonOut>("/comparisons", {
        baseline_run_id: baseline?.id,
        candidate_run_id: candidate?.id,
      });
    },
    { onSuccess: (comparison) => router.push(`/regressions/${comparison.id}`) },
  );
  const toggle = (run: RunSummary) =>
    setPicked((items) =>
      items.some((item) => item.id === run.id)
        ? items.filter((item) => item.id !== run.id)
        : [...items, run].slice(-2),
    );
  const filtered = Boolean(state.search || state.project || state.status || state.environment);

  return (
    <Page
      title="Evaluations"
      description="Every run of your datasets against a version of your application."
      actions={
        <>
          <Button asChild>
            <Link href="/evaluations/profiles">Profiles</Link>
          </Button>
          {can("developer") && (
            <Button asChild variant="primary">
              <Link href="/evaluations/new">New evaluation</Link>
            </Button>
          )}
        </>
      }
    >
      <FilterBar>
        <SearchInput placeholder="Search runs" value={state.search} onChange={(search) => set({ search })} />
        <ProjectFilter value={state.project} onChange={(project) => set({ project })} />
        <FilterSelect
          label="Status"
          all="Any status"
          value={state.status}
          onChange={(status) => set({ status })}
          options={STATUSES}
        />
        <FilterSelect
          label="Environment"
          all="All environments"
          value={state.environment}
          onChange={(environment) => set({ environment })}
          options={ENVIRONMENTS}
        />
      </FilterBar>
      <Loaded query={runs}>
        {(data) =>
          data.total === 0 ? (
            <EmptyState title={filtered ? "No matching runs" : "No evaluations yet"}>
              {filtered
                ? "Try another search or filter."
                : "Run a dataset against your application to see results here."}
            </EmptyState>
          ) : (
            <div className="space-y-3">
              <div className="flex min-h-8 flex-wrap items-center justify-between gap-3">
                <StripLegend />
                {can("developer") && (
                  <div className="flex items-center gap-3 text-[13px] text-ink-2">
                    {picked.length < 2 ? "Tick two finished runs of one project to compare them." : null}
                    <Button
                      size="sm"
                      disabled={picked.length !== 2}
                      pending={compare.isPending}
                      onClick={() => compare.mutate()}
                    >
                      Compare runs
                    </Button>
                  </div>
                )}
              </div>
              <RunTable
                runs={data.items}
                select={
                  can("developer")
                    ? (run) => (
                        <Checkbox
                          aria-label={`Compare ${run.name}`}
                          disabled={run.status !== "completed"}
                          checked={picked.some((item) => item.id === run.id)}
                          onCheckedChange={() => toggle(run)}
                        />
                      )
                    : undefined
                }
              />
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
