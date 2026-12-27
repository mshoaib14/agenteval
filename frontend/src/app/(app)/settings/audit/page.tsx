"use client";

import { FilterBar, FilterSelect } from "@/components/filters";
import { Loaded, Page } from "@/components/page";
import { EmptyState, Pagination, Table } from "@/components/ui/display";
import type { AuditEventOut, Page as PageOf } from "@/lib/api/types";
import { useApi, useUrlState } from "@/lib/hooks";
import { PAGE_SIZE } from "@/lib/options";
import { useSession } from "@/lib/session";
import { formatDateTime, humanize } from "@/lib/utils";

const DEFAULTS = { action: "" };
const AREAS = [
  "api_key",
  "comparison",
  "dataset",
  "experiment",
  "integration",
  "mcp",
  "member",
  "organization",
  "profile",
  "project",
  "provider",
  "run",
  "security",
  "test_case",
  "webhook",
];

export default function AuditPage() {
  const { can } = useSession();
  const [state, set] = useUrlState(DEFAULTS);
  const events = useApi<PageOf<AuditEventOut>>(can("admin") ? "/audit-events" : null, {
    action: state.action && `${state.action}.`,
    limit: PAGE_SIZE,
    offset: (state.page - 1) * PAGE_SIZE,
  });
  return (
    <Page
      title="Audit log"
      breadcrumbs={[{ label: "Organization", href: "/settings/organization" }]}
      description="Who changed what in this workspace. Entries cannot be edited, and credentials are never recorded."
    >
      {!can("admin") ? (
        <EmptyState title="Only admins see the audit log" />
      ) : (
        <>
          <FilterBar>
            <FilterSelect
              label="Area"
              all="Every area"
              value={state.action}
              onChange={(action) => set({ action })}
              options={AREAS.map((value) => ({ value, label: value === "mcp" ? "MCP" : humanize(value) }))}
            />
          </FilterBar>
          <Loaded query={events}>
            {(data) =>
              data.total === 0 ? (
                <EmptyState title="Nothing recorded yet" />
              ) : (
                <div className="space-y-3">
                  <Table>
                    <thead>
                      <tr>
                        <th scope="col">When</th>
                        <th scope="col">Who</th>
                        <th scope="col">Action</th>
                        <th scope="col">On</th>
                        <th scope="col">Address</th>
                      </tr>
                    </thead>
                    <tbody>
                      {data.items.map((event) => (
                        <tr key={event.id}>
                          <td className="whitespace-nowrap text-ink-2">{formatDateTime(event.created_at)}</td>
                          <td>{event.actor_label}</td>
                          <td className="font-medium">{humanize(event.action)}</td>
                          <td className="max-w-md truncate">{event.target_label ?? event.target_id}</td>
                          <td className="text-ink-2">{event.ip_address}</td>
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
        </>
      )}
    </Page>
  );
}
