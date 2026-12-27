"use client";

import { ChevronDown } from "lucide-react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useState } from "react";
import { toast } from "sonner";

import { CaseForm } from "@/components/case-form";
import { DatasetForm } from "@/components/dataset-form";
import { FilterBar, FilterSelect } from "@/components/filters";
import { Loaded, Page } from "@/components/page";
import { Button } from "@/components/ui/button";
import { Confirm, Dialog } from "@/components/ui/dialog";
import { Badge, EmptyState, Pagination, SearchInput, Section, Table, Time } from "@/components/ui/display";
import { Menu, MenuItem } from "@/components/ui/menu";
import { api } from "@/lib/api/client";
import type { CaseOut, DatasetOut, DatasetVersionOut, Page as PageOf } from "@/lib/api/types";
import { useAction, useApi, useUrlState } from "@/lib/hooks";
import { PAGE_SIZE } from "@/lib/options";
import { useSession } from "@/lib/session";
import { label, plural } from "@/lib/utils";

const DEFAULTS = { search: "", tag: "" };

export default function DatasetPage() {
  const { id } = useParams<{ id: string }>();
  const dataset = useApi<DatasetOut>(`/datasets/${id}`);
  return <Loaded query={dataset}>{(data) => <Dataset dataset={data} />}</Loaded>;
}

/** What a case checks, in words, so the table shows more than its input. */
function describeChecks(item: CaseOut): string {
  const { criteria } = item;
  const checks = [
    item.expected_output && "exact output",
    item.reference_answer && "reference answer",
    criteria?.must_include?.length && "required phrases",
    criteria?.must_not_include?.length && "forbidden phrases",
    criteria?.key_points?.length && "key points",
    item.expected_tool_calls?.length && plural(item.expected_tool_calls.length, "tool call"),
    item.expected_documents?.length && plural(item.expected_documents.length, "document"),
    criteria?.json_schema && "JSON schema",
    criteria?.expected_behavior === "refuse" && "refusal",
    criteria?.allowed_tools?.length === 0 && "no tool calls",
  ].filter(Boolean);
  return checks.length ? checks.join(", ") : "Nothing yet";
}

function Dataset({ dataset }: { dataset: DatasetOut }) {
  const router = useRouter();
  const { can } = useSession();
  const [state, set] = useUrlState(DEFAULTS);
  const [editing, setEditing] = useState(false);
  const [open, setOpen] = useState<CaseOut | "new" | null>(null);
  const cases = useApi<PageOf<CaseOut>>(`/datasets/${dataset.id}/cases`, {
    search: state.search,
    tag: state.tag,
    limit: PAGE_SIZE,
    offset: (state.page - 1) * PAGE_SIZE,
  });
  const tags = useApi<string[]>(`/datasets/${dataset.id}/tags`);
  const removeCase = useAction((id: string) => api.delete(`/datasets/${dataset.id}/cases/${id}`), {
    success: "Case deleted.",
  });
  const remove = useAction(() => api.delete(`/datasets/${dataset.id}`), {
    success: "Dataset deleted.",
    onSuccess: () => router.push("/datasets"),
  });
  const download = (format: string, extension: string) =>
    api
      .download(`/datasets/${dataset.id}/export`, { format }, `dataset.${extension}`)
      .catch((error: Error) => toast.error(error.message));
  const editable = can("developer");

  return (
    <Page
      title={dataset.name}
      breadcrumbs={[{ label: "Datasets", href: "/datasets" }]}
      heading={
        <>
          {dataset.name}
          <Badge>{label(dataset.category)}</Badge>
        </>
      }
      description={dataset.description}
      actions={
        <>
          <Menu
            trigger={
              <Button>
                Export <ChevronDown />
              </Button>
            }
          >
            <MenuItem onSelect={() => download("json", "json")}>JSON</MenuItem>
            <MenuItem onSelect={() => download("jsonl", "jsonl")}>JSONL</MenuItem>
            <MenuItem onSelect={() => download("promptfoo", "yaml")}>Promptfoo config</MenuItem>
          </Menu>
          {editable && (
            <>
              <Button asChild>
                <Link href={`/datasets/${dataset.id}/import`}>Import</Link>
              </Button>
              <Button onClick={() => setEditing(true)}>Edit</Button>
              <Button variant="primary" onClick={() => setOpen("new")}>
                Add case
              </Button>
            </>
          )}
        </>
      }
    >
      <FilterBar>
        <SearchInput placeholder="Search cases" value={state.search} onChange={(search) => set({ search })} />
        <FilterSelect
          label="Tag"
          all="All tags"
          value={state.tag}
          onChange={(tag) => set({ tag })}
          options={(tags.data ?? []).map((tag) => ({ value: tag, label: tag }))}
        />
      </FilterBar>
      <Loaded query={cases}>
        {(data) =>
          data.total === 0 ? (
            <EmptyState title={state.search || state.tag ? "No matching cases" : "No cases yet"}>
              {state.search || state.tag
                ? "Try another search or tag."
                : "Add cases by hand or import a file."}
            </EmptyState>
          ) : (
            <div className="space-y-3">
              <Table>
                <thead>
                  <tr>
                    <th scope="col">Case</th>
                    <th scope="col">Checks</th>
                    <th scope="col">Tags</th>
                    <th scope="col" aria-label="Actions" />
                  </tr>
                </thead>
                <tbody>
                  {data.items.map((item) => (
                    <tr key={item.id}>
                      <td className="max-w-xl">
                        <button
                          type="button"
                          onClick={() => setOpen(item)}
                          className="block max-w-full truncate text-left font-medium hover:underline"
                        >
                          {item.name || item.input}
                        </button>
                        {item.name && <span className="block truncate text-xs text-ink-3">{item.input}</span>}
                      </td>
                      <td className="text-ink-2">{describeChecks(item)}</td>
                      <td>
                        <span className="flex flex-wrap gap-1">
                          {item.tags?.map((tag) => (
                            <Badge key={tag}>{tag}</Badge>
                          ))}
                        </span>
                      </td>
                      <td className="text-right">
                        {editable && (
                          <Confirm
                            title="Delete this case?"
                            description="Past runs keep their own copy of it."
                            action="Delete case"
                            onConfirm={() => removeCase.mutate(item.id)}
                          >
                            <Button size="sm" variant="ghost">
                              Delete
                            </Button>
                          </Confirm>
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
      <Snapshots dataset={dataset} />
      {editable && (
        <Confirm
          title={`Delete ${dataset.name}?`}
          description="Profiles that use it are deleted too. Finished runs keep the snapshot they were scored with."
          action="Delete dataset"
          onConfirm={() => remove.mutate()}
        >
          <Button>Delete dataset</Button>
        </Confirm>
      )}
      <Dialog open={editing} onOpenChange={setEditing} title="Edit dataset">
        <DatasetForm dataset={dataset} onDone={() => setEditing(false)} />
      </Dialog>
      <Dialog
        wide
        open={open !== null}
        onOpenChange={() => setOpen(null)}
        title={open === "new" ? "Add case" : "Edit case"}
      >
        <CaseForm
          datasetId={dataset.id}
          item={open === "new" || open === null ? undefined : open}
          onDone={() => setOpen(null)}
        />
      </Dialog>
    </Page>
  );
}

function Snapshots({ dataset }: { dataset: DatasetOut }) {
  const { can } = useSession();
  const versions = useApi<DatasetVersionOut[]>(`/datasets/${dataset.id}/versions`);
  const create = useAction(() => api.post<DatasetVersionOut>(`/datasets/${dataset.id}/versions`), {
    success: (version) => `Snapshot ${version.number} holds the current cases.`,
  });
  return (
    <Section
      title="Snapshots"
      description="Every run is scored against a frozen copy of the cases. A new one is made only when something changed."
      actions={
        can("developer") &&
        dataset.case_count > 0 && (
          <Button size="sm" pending={create.isPending} onClick={() => create.mutate()}>
            Take a snapshot
          </Button>
        )
      }
    >
      <Loaded query={versions}>
        {(data) =>
          data.length === 0 ? (
            <p className="text-ink-2">None yet. The first run makes one.</p>
          ) : (
            <Table>
              <thead>
                <tr>
                  <th scope="col">Snapshot</th>
                  <th scope="col">Cases</th>
                  <th scope="col">Content hash</th>
                  <th scope="col">Created</th>
                </tr>
              </thead>
              <tbody>
                {data.map((version) => (
                  <tr key={version.id}>
                    <td className="font-medium">{version.number}</td>
                    <td>{version.case_count}</td>
                    <td className="font-mono text-xs">{version.content_hash.slice(0, 12)}</td>
                    <td className="text-ink-2">
                      <Time iso={version.created_at} />
                    </td>
                  </tr>
                ))}
              </tbody>
            </Table>
          )
        }
      </Loaded>
    </Section>
  );
}
