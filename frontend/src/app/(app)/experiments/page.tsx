"use client";

import Link from "next/link";

import { FilterBar, ProjectFilter, useProjects } from "@/components/filters";
import { Loaded, Page } from "@/components/page";
import { DemoBadge, StatusBadge } from "@/components/status";
import { Button } from "@/components/ui/button";
import { EmptyState, Pagination, RowLink, Table, Time } from "@/components/ui/display";
import type { ExperimentListItem, Page as PageOf } from "@/lib/api/types";
import { useApi, useUrlState } from "@/lib/hooks";
import { PAGE_SIZE } from "@/lib/options";
import { useSession } from "@/lib/session";

const DEFAULTS = { project: "" };

export default function ExperimentsPage() {
  const { can } = useSession();
  const [state, set] = useUrlState(DEFAULTS);
  const projects = useProjects();
  const names = new Map(projects.data?.items.map((item) => [item.id, item.name]));
  const experiments = useApi<PageOf<ExperimentListItem>>(
    "/experiments",
    { project_id: state.project, limit: PAGE_SIZE, offset: (state.page - 1) * PAGE_SIZE },
    {
      refetchInterval: (query) =>
        query.state.data?.items.some((item) => item.status === "running") ? 2000 : false,
    },
  );
  return (
    <Page
      title="Experiments"
      description="Run several models, prompts or versions against the same frozen dataset and compare them case by case."
      actions={
        can("developer") && (
          <Button asChild variant="primary">
            <Link href="/experiments/new">New experiment</Link>
          </Button>
        )
      }
    >
      <FilterBar>
        <ProjectFilter value={state.project} onChange={(project) => set({ project })} />
      </FilterBar>
      <Loaded query={experiments}>
        {(data) =>
          data.total === 0 ? (
            <EmptyState title="No experiments yet">
              Compare two or more variants before you decide which one to release.
            </EmptyState>
          ) : (
            <div className="space-y-3">
              <Table>
                <thead>
                  <tr>
                    <th scope="col">Experiment</th>
                    <th scope="col">Project</th>
                    <th scope="col">Variants</th>
                    <th scope="col">Status</th>
                    <th scope="col">Highest score</th>
                    <th scope="col">Created</th>
                  </tr>
                </thead>
                <tbody>
                  {data.items.map((item) => (
                    <tr key={item.id}>
                      <td className="max-w-96">
                        <RowLink href={`/experiments/${item.id}`} className="block truncate">
                          {item.name}
                        </RowLink>
                        <span className="block truncate text-xs text-ink-3">{item.hypothesis}</span>
                      </td>
                      <td>{names.get(item.project_id)}</td>
                      <td>{item.variant_labels.join(", ")}</td>
                      <td>
                        <span className="flex gap-1.5">
                          <StatusBadge status={item.status} />
                          {item.is_demo && <DemoBadge />}
                        </span>
                      </td>
                      <td>{item.best_label}</td>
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
