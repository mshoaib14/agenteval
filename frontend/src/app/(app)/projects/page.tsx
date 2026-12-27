"use client";

import { useRouter, useSearchParams } from "next/navigation";
import { useState } from "react";

import { FilterBar, FilterSelect } from "@/components/filters";
import { Loaded, Page } from "@/components/page";
import { ProjectForm } from "@/components/project-form";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { EmptyState, Pagination, RowLink, SearchInput, Table, Time } from "@/components/ui/display";
import type { Page as PageOf, ProjectListItem } from "@/lib/api/types";
import { useApi, useUrlState } from "@/lib/hooks";
import { PAGE_SIZE, PROJECT_TYPES } from "@/lib/options";
import { useSession } from "@/lib/session";
import { formatNumber, formatPercent, formatScore, label } from "@/lib/utils";

const DEFAULTS = { search: "", type: "" };

export default function ProjectsPage() {
  const router = useRouter();
  const { can } = useSession();
  const [open, setOpen] = useState(useSearchParams().has("new"));
  const [state, set] = useUrlState(DEFAULTS);
  const projects = useApi<PageOf<ProjectListItem>>("/projects", {
    search: state.search,
    type: state.type,
    limit: PAGE_SIZE,
    offset: (state.page - 1) * PAGE_SIZE,
  });
  const create = can("developer") && (
    <Button variant="primary" onClick={() => setOpen(true)}>
      New project
    </Button>
  );
  return (
    <Page
      title="Projects"
      description="Each project is one application you test and release."
      actions={create}
    >
      <FilterBar>
        <SearchInput
          placeholder="Search projects"
          value={state.search}
          onChange={(search) => set({ search })}
        />
        <FilterSelect
          label="Type"
          all="All types"
          value={state.type}
          onChange={(type) => set({ type })}
          options={PROJECT_TYPES}
        />
      </FilterBar>
      <Loaded query={projects}>
        {(data) =>
          data.total === 0 ? (
            <EmptyState title={state.search || state.type ? "No matching projects" : "No projects yet"}>
              {state.search || state.type
                ? "Try another search or type."
                : "Create one for the assistant, RAG application or agent you want to test."}
            </EmptyState>
          ) : (
            <div className="space-y-3">
              <Table>
                <thead>
                  <tr>
                    <th scope="col">Project</th>
                    <th scope="col">Type</th>
                    <th scope="col">Datasets</th>
                    <th scope="col">Runs</th>
                    <th scope="col">Last pass rate</th>
                    <th scope="col">Last score</th>
                    <th scope="col">Last run</th>
                  </tr>
                </thead>
                <tbody>
                  {data.items.map((project) => (
                    <tr key={project.id}>
                      <td className="max-w-96">
                        <RowLink href={`/projects/${project.id}`} className="block truncate">
                          {project.name}
                        </RowLink>
                        <span className="block truncate text-xs text-ink-3">{project.description}</span>
                      </td>
                      <td>{label(project.type)}</td>
                      <td>{formatNumber(project.dataset_count)}</td>
                      <td>{formatNumber(project.run_count)}</td>
                      <td>{formatPercent(project.last_pass_rate)}</td>
                      <td>{formatScore(project.last_score)}</td>
                      <td className="text-ink-2">
                        <Time iso={project.last_run_at} />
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
      <Dialog open={open} onOpenChange={setOpen} title="New project">
        <ProjectForm onDone={(project) => router.push(`/projects/${project.id}`)} />
      </Dialog>
    </Page>
  );
}
