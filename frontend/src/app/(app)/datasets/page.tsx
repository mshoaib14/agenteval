"use client";

import { MoreHorizontal } from "lucide-react";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { DatasetForm } from "@/components/dataset-form";
import { FilterBar, FilterSelect, ProjectFilter, useProjects } from "@/components/filters";
import { Loaded, Page } from "@/components/page";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { Badge, EmptyState, Pagination, RowLink, SearchInput, Table, Time } from "@/components/ui/display";
import { Menu, MenuItem } from "@/components/ui/menu";
import { api } from "@/lib/api/client";
import type { DatasetOut, ExampleDataset, Page as PageOf } from "@/lib/api/types";
import { useAction, useApi, useUrlState } from "@/lib/hooks";
import { CATEGORIES, PAGE_SIZE } from "@/lib/options";
import { useSession } from "@/lib/session";
import { formatNumber, label, plural } from "@/lib/utils";

const DEFAULTS = { search: "", category: "", project: "" };

export default function DatasetsPage() {
  const router = useRouter();
  const { can } = useSession();
  const [open, setOpen] = useState<"new" | "examples" | null>(null);
  const [state, set] = useUrlState(DEFAULTS);
  const projects = useProjects();
  const datasets = useApi<PageOf<DatasetOut>>("/datasets", {
    search: state.search,
    category: state.category,
    project_id: state.project,
    limit: PAGE_SIZE,
    offset: (state.page - 1) * PAGE_SIZE,
  });
  const duplicate = useAction((id: string) => api.post<DatasetOut>(`/datasets/${id}/duplicate`), {
    success: (copy) => `Created ${copy.name}.`,
  });
  const names = new Map(projects.data?.items.map((item) => [item.id, item.name]));
  const filtered = Boolean(state.search || state.category || state.project);
  return (
    <Page
      title="Datasets"
      description="The questions and tasks your application is tested with, and what a good answer looks like."
      actions={
        can("developer") && (
          <>
            <Button onClick={() => setOpen("examples")}>Add an example</Button>
            <Button variant="primary" onClick={() => setOpen("new")}>
              New dataset
            </Button>
          </>
        )
      }
    >
      <FilterBar>
        <SearchInput
          placeholder="Search datasets"
          value={state.search}
          onChange={(search) => set({ search })}
        />
        <FilterSelect
          label="Category"
          all="All categories"
          value={state.category}
          onChange={(category) => set({ category })}
          options={CATEGORIES}
        />
        <ProjectFilter value={state.project} onChange={(project) => set({ project })} />
      </FilterBar>
      <Loaded query={datasets}>
        {(data) =>
          data.total === 0 ? (
            <EmptyState title={filtered ? "No matching datasets" : "No datasets yet"}>
              {filtered
                ? "Try another search or filter."
                : "Create one and import cases from JSON or JSONL, or start with one of seven examples."}
            </EmptyState>
          ) : (
            <div className="space-y-3">
              <Table>
                <thead>
                  <tr>
                    <th scope="col">Dataset</th>
                    <th scope="col">Category</th>
                    <th scope="col">Project</th>
                    <th scope="col">Cases</th>
                    <th scope="col">Tags</th>
                    <th scope="col">Updated</th>
                    <th scope="col" aria-label="Actions" />
                  </tr>
                </thead>
                <tbody>
                  {data.items.map((dataset) => (
                    <tr key={dataset.id}>
                      <td className="max-w-96">
                        <RowLink href={`/datasets/${dataset.id}`} className="block truncate">
                          {dataset.name}
                        </RowLink>
                        <span className="block truncate text-xs text-ink-3">{dataset.description}</span>
                      </td>
                      <td>{label(dataset.category)}</td>
                      <td>{dataset.project_id ? names.get(dataset.project_id) : "Shared"}</td>
                      <td>{formatNumber(dataset.case_count)}</td>
                      <td>
                        <span className="flex flex-wrap gap-1">
                          {dataset.tags.map((tag) => (
                            <Badge key={tag}>{tag}</Badge>
                          ))}
                        </span>
                      </td>
                      <td className="text-ink-2">
                        <Time iso={dataset.updated_at} />
                      </td>
                      <td className="text-right">
                        {can("developer") && (
                          <Menu
                            trigger={
                              <Button variant="ghost" size="icon" aria-label={`Actions for ${dataset.name}`}>
                                <MoreHorizontal />
                              </Button>
                            }
                          >
                            <MenuItem onSelect={() => duplicate.mutate(dataset.id)}>Duplicate</MenuItem>
                            <MenuItem onSelect={() => router.push(`/datasets/${dataset.id}/import`)}>
                              Import cases
                            </MenuItem>
                          </Menu>
                        )}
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
      <Dialog open={open === "new"} onOpenChange={() => setOpen(null)} title="New dataset">
        <DatasetForm onDone={(dataset) => router.push(`/datasets/${dataset.id}`)} />
      </Dialog>
      <Dialog
        wide
        open={open === "examples"}
        onOpenChange={() => setOpen(null)}
        title="Example datasets"
        description="Adds your own copy that you can edit."
      >
        <Examples onDone={(dataset) => router.push(`/datasets/${dataset.id}`)} />
      </Dialog>
    </Page>
  );
}

function Examples({ onDone }: { onDone: (dataset: DatasetOut) => void }) {
  const examples = useApi<ExampleDataset[]>("/datasets/examples");
  const add = useAction((key: string) => api.post<DatasetOut>("/datasets/examples", { key }), {
    success: "Dataset added.",
    onSuccess: onDone,
  });
  return (
    <Loaded query={examples}>
      {(data) => (
        <ul className="divide-y divide-line">
          {data.map((example) => (
            <li
              key={example.key}
              className="flex items-center justify-between gap-6 py-3 first:pt-0 last:pb-0"
            >
              <div>
                <h3 className="font-medium">{example.name}</h3>
                <p className="text-[13px] text-ink-2">{example.description}</p>
                <p className="text-xs text-ink-3">{plural(example.case_count, "case")}</p>
              </div>
              <Button
                size="sm"
                aria-label={`Add ${example.name}`}
                disabled={add.isPending}
                onClick={() => add.mutate(example.key)}
              >
                Add
              </Button>
            </li>
          ))}
        </ul>
      )}
    </Loaded>
  );
}
