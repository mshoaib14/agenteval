"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { useState } from "react";
import { Controller, useForm } from "react-hook-form";
import { z } from "zod";

import { Loaded, Page } from "@/components/page";
import { SecretOnce } from "@/components/secret-once";
import { Button } from "@/components/ui/button";
import { Confirm, Dialog, DialogActions } from "@/components/ui/dialog";
import { Badge, EmptyState, Table, TextLink, Time } from "@/components/ui/display";
import { Checkbox, Field, FormError, Input, Select } from "@/components/ui/form";
import { api } from "@/lib/api/client";
import type { ApiKeyCreated, ApiKeyOut } from "@/lib/api/types";
import { useAction, useApi } from "@/lib/hooks";
import { useSession } from "@/lib/session";
import { formatDateTime } from "@/lib/utils";

export default function ApiKeysPage() {
  const { can } = useSession();
  const [open, setOpen] = useState(false);
  const [created, setCreated] = useState<ApiKeyCreated | null>(null);
  const keys = useApi<ApiKeyOut[]>(can("admin") ? "/api-keys" : null);
  const revoke = useAction((id: string) => api.delete(`/api-keys/${id}`), { success: "Key revoked." });
  const close = () => {
    setOpen(false);
    setCreated(null);
  };
  return (
    <Page
      title="API keys"
      description={
        <>
          For pipelines and scripts. A key belongs to this workspace, not to a person. See the{" "}
          <TextLink href="/docs">documentation</TextLink> for how to use one.
        </>
      }
      actions={
        can("admin") && (
          <Button variant="primary" onClick={() => setOpen(true)}>
            New key
          </Button>
        )
      }
    >
      {!can("admin") ? (
        <EmptyState title="Only admins manage API keys">
          Ask an admin or owner of this workspace for one.
        </EmptyState>
      ) : (
        <Loaded query={keys}>
          {(data) =>
            data.length === 0 ? (
              <EmptyState title="No API keys yet">
                Create one to run evaluations from GitHub Actions.
              </EmptyState>
            ) : (
              <Table>
                <thead>
                  <tr>
                    <th scope="col">Name</th>
                    <th scope="col">Key</th>
                    <th scope="col">Can</th>
                    <th scope="col">Last used</th>
                    <th scope="col">Expires</th>
                    <th scope="col" aria-label="Actions" />
                  </tr>
                </thead>
                <tbody>
                  {data.map((key) => (
                    <tr key={key.id} className={key.revoked_at ? "text-ink-3" : undefined}>
                      <td className="font-medium">{key.name}</td>
                      <td className="font-mono text-xs">{key.prefix}…</td>
                      <td>
                        <span className="flex gap-1">
                          {key.scopes.map((scope) => (
                            <Badge key={scope}>{scope}</Badge>
                          ))}
                        </span>
                      </td>
                      <td>
                        <Time iso={key.last_used_at} />
                      </td>
                      <td>{key.expires_at ? formatDateTime(key.expires_at) : "Never"}</td>
                      <td className="text-right">
                        {key.revoked_at ? (
                          "Revoked"
                        ) : (
                          <Confirm
                            title={`Revoke ${key.name}?`}
                            description="Anything that uses this key stops working at once. This cannot be undone."
                            action="Revoke key"
                            onConfirm={() => revoke.mutate(key.id)}
                          >
                            <Button size="sm" variant="ghost">
                              Revoke
                            </Button>
                          </Confirm>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </Table>
            )
          }
        </Loaded>
      )}
      <Dialog open={open} onOpenChange={close} title={created ? "Copy your key" : "New API key"}>
        {created ? (
          <SecretOnce value={created.key} onDone={close}>
            This is the only time the key is shown. AgentEval stores a hash and cannot recover it.
          </SecretOnce>
        ) : (
          <KeyForm onCreated={setCreated} />
        )}
      </Dialog>
    </Page>
  );
}

const SCOPES = [
  { value: "read", name: "Read", hint: "See projects, datasets, runs and results." },
  { value: "evaluate", name: "Evaluate", hint: "Also start runs, scans and comparisons. Right for CI." },
  { value: "write", name: "Write", hint: "Also change projects, datasets and profiles." },
] as const;

const schema = z.object({
  name: z.string().trim().min(1, "Name the key after where it is used.").max(120),
  scopes: z.array(z.enum(["read", "evaluate", "write"])).min(1, "Choose at least one permission."),
  expires_in_days: z.string(),
});

function KeyForm({ onCreated }: { onCreated: (key: ApiKeyCreated) => void }) {
  const form = useForm<z.infer<typeof schema>>({
    resolver: zodResolver(schema),
    defaultValues: { name: "", scopes: ["read", "evaluate"], expires_in_days: "90" },
  });
  const create = useAction(
    (values: z.infer<typeof schema>) =>
      api.post<ApiKeyCreated>("/api-keys", {
        ...values,
        expires_in_days: values.expires_in_days ? Number(values.expires_in_days) : null,
      }),
    { onSuccess: onCreated, quiet: true },
  );
  return (
    <form className="space-y-4" onSubmit={form.handleSubmit((values) => create.mutate(values))}>
      <Field label="Name" error={form.formState.errors.name?.message}>
        <Input placeholder="GitHub Actions" {...form.register("name")} />
      </Field>
      <fieldset>
        <legend className="mb-2 text-[13px] font-medium">Permissions</legend>
        <Controller
          control={form.control}
          name="scopes"
          render={({ field }) => (
            <ul className="space-y-2.5">
              {SCOPES.map((scope) => (
                <li key={scope.value}>
                  <label className="flex items-start gap-2.5">
                    <Checkbox
                      className="mt-0.5"
                      checked={field.value.includes(scope.value)}
                      onCheckedChange={(checked) =>
                        field.onChange(
                          checked
                            ? [...field.value, scope.value]
                            : field.value.filter((item) => item !== scope.value),
                        )
                      }
                    />
                    <span>
                      {scope.name}
                      <span className="block text-[13px] text-ink-2">{scope.hint}</span>
                    </span>
                  </label>
                </li>
              ))}
            </ul>
          )}
        />
        {form.formState.errors.scopes && (
          <p role="alert" className="mt-2 text-[13px] text-fail">
            {form.formState.errors.scopes.message}
          </p>
        )}
      </fieldset>
      <Field label="Expires">
        <Select {...form.register("expires_in_days")}>
          <option value="30">In 30 days</option>
          <option value="90">In 90 days</option>
          <option value="365">In a year</option>
          <option value="">Never</option>
        </Select>
      </Field>
      <FormError>{create.error?.message}</FormError>
      <DialogActions>
        <Button type="submit" variant="primary" pending={create.isPending}>
          Create key
        </Button>
      </DialogActions>
    </form>
  );
}
