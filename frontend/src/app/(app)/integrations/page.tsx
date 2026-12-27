"use client";

import { useState } from "react";

import { type Connection, ConnectionForm } from "@/components/connection-form";
import { McpTools } from "@/components/mcp-tools";
import { Loaded, Page } from "@/components/page";
import { StatusBadge } from "@/components/status";
import { Button } from "@/components/ui/button";
import { Confirm, Dialog } from "@/components/ui/dialog";
import { Notice, Section, Table, Time } from "@/components/ui/display";
import { Switch } from "@/components/ui/form";
import { Webhooks } from "@/components/webhooks";
import { api } from "@/lib/api/client";
import type { IntegrationOut, ProviderOut } from "@/lib/api/types";
import { useAction, useApi } from "@/lib/hooks";
import { CATALOG, type CatalogEntry, entryOf } from "@/lib/integrations";
import { useSession } from "@/lib/session";
import { label } from "@/lib/utils";

export default function IntegrationsPage() {
  const { can } = useSession();
  const [open, setOpen] = useState<{ entry: CatalogEntry; connection?: Connection } | null>(null);
  const [mcpId, setMcpId] = useState<string | null>(null);
  const providers = useApi<ProviderOut[]>("/providers");
  const integrations = useApi<IntegrationOut[]>("/integrations");
  const mcp = integrations.data?.find((item) => item.id === mcpId);
  const connected = [
    ...(providers.data ?? []).map((item) => ({ item, path: "/providers" })),
    ...(integrations.data ?? []).map((item) => ({ item, path: "/integrations" })),
  ];
  return (
    <Page
      title="Integrations"
      description="All optional. AgentEval works without any of them, using its built-in reference agent and rule-based metrics."
    >
      {!can("admin") && <Notice>Only admins can add or change connections.</Notice>}
      <Loaded query={providers}>
        {() => (
          <Loaded query={integrations}>
            {() =>
              connected.length > 0 && (
                <Section title="Connected">
                  <Table>
                    <thead>
                      <tr>
                        <th scope="col">Name</th>
                        <th scope="col">Type</th>
                        <th scope="col">Credential</th>
                        <th scope="col">Status</th>
                        <th scope="col">Last tested</th>
                        <th scope="col" aria-label="Actions" />
                      </tr>
                    </thead>
                    <tbody>
                      {connected.map(({ item, path }) => (
                        <ConnectionRow
                          key={item.id}
                          connection={item}
                          path={path}
                          onEdit={() => {
                            const entry = entryOf(item.kind);
                            if (entry) setOpen({ entry, connection: item });
                          }}
                          onTools={() => setMcpId(item.id)}
                        />
                      ))}
                    </tbody>
                  </Table>
                </Section>
              )
            }
          </Loaded>
        )}
      </Loaded>
      <Section title="Available">
        <ul className="grid gap-px overflow-hidden rounded-lg border border-line bg-line sm:grid-cols-2 xl:grid-cols-3">
          {CATALOG.map((entry) => (
            <li key={entry.kind} className="flex flex-col gap-3 bg-raised p-4">
              <div className="flex-1">
                <h3 className="font-semibold">{entry.name}</h3>
                <p className="mt-0.5 text-[13px] text-ink-2">{entry.description}</p>
              </div>
              {can("admin") && (
                <Button
                  size="sm"
                  className="self-start"
                  aria-label={`Connect ${entry.name}`}
                  onClick={() => setOpen({ entry })}
                >
                  Connect
                </Button>
              )}
            </li>
          ))}
        </ul>
      </Section>
      <Webhooks />
      <Dialog
        open={open !== null}
        onOpenChange={() => setOpen(null)}
        title={open?.connection ? `Edit ${open.connection.name}` : `Connect ${open?.entry.name}`}
      >
        {open && (
          <ConnectionForm entry={open.entry} connection={open.connection} onDone={() => setOpen(null)} />
        )}
      </Dialog>
      <Dialog wide open={mcp !== undefined} onOpenChange={() => setMcpId(null)} title={mcp?.name ?? ""}>
        {mcp && <McpTools integration={mcp} />}
      </Dialog>
    </Page>
  );
}

function ConnectionRow({
  connection,
  path,
  onEdit,
  onTools,
}: {
  connection: Connection;
  path: string;
  onEdit: () => void;
  onTools: () => void;
}) {
  const { can } = useSession();
  const url = `${path}/${connection.id}`;
  const test = useAction(() => api.post<{ message: string }>(`${url}/validate`), {
    success: (result) => result.message,
  });
  const toggle = useAction((enabled: boolean) => api.patch(url, { enabled }));
  const remove = useAction(() => api.delete(url), { success: `${connection.name} disconnected.` });
  return (
    <tr>
      <td className="font-medium">{connection.name}</td>
      <td>{label(connection.kind)}</td>
      <td className="font-mono text-xs">{connection.secret_hint ?? "None"}</td>
      <td className="max-w-xs">
        <StatusBadge status={connection.status} />
        {connection.status_message && (
          <span className="mt-0.5 block text-xs text-ink-3">{connection.status_message}</span>
        )}
      </td>
      <td className="text-ink-2">
        <Time iso={connection.last_checked_at} />
      </td>
      <td>
        <span className="flex items-center justify-end gap-1.5">
          {connection.kind === "mcp" && (
            <Button size="sm" variant="ghost" onClick={onTools}>
              Tools
            </Button>
          )}
          {can("admin") && (
            <>
              {"enabled" in connection && ["langfuse", "github"].includes(connection.kind) && (
                <Switch
                  aria-label={`Use ${connection.name}`}
                  checked={connection.enabled}
                  disabled={toggle.isPending}
                  onCheckedChange={(enabled) => toggle.mutate(enabled)}
                />
              )}
              <Button size="sm" variant="ghost" pending={test.isPending} onClick={() => test.mutate()}>
                Test
              </Button>
              <Button size="sm" variant="ghost" onClick={onEdit}>
                Edit
              </Button>
              <Confirm
                title={`Disconnect ${connection.name}?`}
                description="Its stored credential is deleted. Profiles that use it need another provider before they run again."
                action="Disconnect"
                onConfirm={() => remove.mutate()}
              >
                <Button size="sm" variant="ghost">
                  Disconnect
                </Button>
              </Confirm>
            </>
          )}
        </span>
      </td>
    </tr>
  );
}
