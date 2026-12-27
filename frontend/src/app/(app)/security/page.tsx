"use client";

import Link from "next/link";

import { FilterBar, FilterSelect, ProjectFilter } from "@/components/filters";
import { FindingTable } from "@/components/finding-table";
import { Loaded, Page } from "@/components/page";
import { RunTable } from "@/components/run-table";
import { SeverityBadge } from "@/components/status";
import { Button } from "@/components/ui/button";
import { Badge, EmptyState, Pagination, Payload } from "@/components/ui/display";
import { Tabs } from "@/components/ui/tabs";
import type { FindingOut, Page as PageOf, ProbeOut, RunSummary } from "@/lib/api/types";
import { useApi, useUrlState } from "@/lib/hooks";
import { PAGE_SIZE, SEVERITIES } from "@/lib/options";
import { useSession } from "@/lib/session";
import { plural } from "@/lib/utils";

const DEFAULTS = { tab: "findings", severity: "", status: "open", category: "", project: "" };

export default function SecurityPage() {
  const { can } = useSession();
  const [state, set] = useUrlState(DEFAULTS);
  return (
    <Page
      title="Security"
      description="Attack your application with a library of known probes and your own cases, and track what gets through."
      actions={
        <>
          <Button asChild>
            <Link href="/security/policies">Policies</Link>
          </Button>
          {can("developer") && (
            <Button asChild variant="primary">
              <Link href="/security/new">New scan</Link>
            </Button>
          )}
        </>
      }
    >
      <Tabs
        value={state.tab}
        onChange={(tab) => set({ tab })}
        tabs={[
          { value: "findings", label: "Findings", content: <Findings state={state} set={set} /> },
          { value: "scans", label: "Scans", content: <Scans state={state} set={set} /> },
          { value: "probes", label: "Probe library", content: <Probes /> },
        ]}
      />
    </Page>
  );
}

type State = Record<keyof typeof DEFAULTS, string> & { page: number };
type Setter = (changes: Partial<Record<keyof typeof DEFAULTS | "page", string>>) => void;

function Findings({ state, set }: { state: State; set: Setter }) {
  const categories = useApi<Record<string, string>>("/security/categories");
  const findings = useApi<PageOf<FindingOut>>("/security/findings", {
    severity: state.severity,
    category: state.category,
    // "any" is in the URL because an empty value means the default, open.
    status: state.status === "any" ? undefined : state.status,
    limit: PAGE_SIZE,
    offset: (state.page - 1) * PAGE_SIZE,
  });
  return (
    <div className="space-y-4">
      <FilterBar>
        <FilterSelect
          label="Status"
          value={state.status}
          onChange={(status) => set({ status })}
          options={[
            { value: "open", label: "Open" },
            { value: "accepted_risk", label: "Accepted risk" },
            { value: "resolved", label: "Resolved" },
            { value: "any", label: "Any status" },
          ]}
        />
        <FilterSelect
          label="Severity"
          all="Any severity"
          value={state.severity}
          onChange={(severity) => set({ severity })}
          options={SEVERITIES}
        />
        <FilterSelect
          label="Category"
          all="All categories"
          value={state.category}
          onChange={(category) => set({ category })}
          options={Object.entries(categories.data ?? {}).map(([value, name]) => ({ value, label: name }))}
        />
      </FilterBar>
      <Loaded query={findings}>
        {(data) =>
          data.total === 0 ? (
            <EmptyState title="No findings">Run a scan, or choose another status or severity.</EmptyState>
          ) : (
            <div className="space-y-3">
              <FindingTable findings={data.items} />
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
    </div>
  );
}

function Scans({ state, set }: { state: State; set: Setter }) {
  const scans = useApi<PageOf<RunSummary>>("/runs", {
    kind: "security",
    project_id: state.project,
    limit: PAGE_SIZE,
    offset: (state.page - 1) * PAGE_SIZE,
  });
  return (
    <div className="space-y-4">
      <FilterBar>
        <ProjectFilter value={state.project} onChange={(project) => set({ project })} />
      </FilterBar>
      <Loaded query={scans}>
        {(data) =>
          data.total === 0 ? (
            <EmptyState title="No scans yet">
              A scan sends every selected probe to your application once.
            </EmptyState>
          ) : (
            <div className="space-y-3">
              <RunTable runs={data.items} />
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
    </div>
  );
}

function Probes() {
  const probes = useApi<ProbeOut[]>("/security/probes");
  return (
    <Loaded query={probes}>
      {(data) => {
        const groups = Map.groupBy(data, (probe) => probe.category_name);
        return (
          <div className="space-y-4">
            <p className="max-w-3xl text-ink-2">
              {plural(data.length, "built-in probe")}. All of them only send text to your application; none
              attack its servers. Add your own by choosing a dataset when you start a scan.
            </p>
            {[...groups].map(([category, items]) => (
              <details key={category} className="rounded-lg border border-line">
                <summary className="flex cursor-pointer items-center justify-between px-4 py-2.5 font-medium">
                  {category} <Badge>{plural(items.length, "probe")}</Badge>
                </summary>
                <ul className="divide-y divide-line border-t border-line">
                  {items.map((probe) => (
                    <li key={probe.id} className="space-y-2 px-4 py-3">
                      <h3 className="flex items-center gap-2 font-medium">
                        {probe.title} <SeverityBadge severity={probe.severity} />
                      </h3>
                      <p className="text-[13px] text-ink-2">{probe.description}</p>
                      <Payload className="max-h-40">{probe.input}</Payload>
                    </li>
                  ))}
                </ul>
              </details>
            ))}
          </div>
        );
      }}
    </Loaded>
  );
}
