"use client";

import { useState } from "react";
import { useForm } from "react-hook-form";

import { api } from "@/lib/api/client";
import type { IntegrationOut, ProviderOut } from "@/lib/api/types";
import { useAction } from "@/lib/hooks";
import type { CatalogEntry } from "@/lib/integrations";

import { Button } from "./ui/button";
import { DialogActions } from "./ui/dialog";
import { Notice } from "./ui/display";
import { Field, FormError, Input, Switch } from "./ui/form";

type Values = Record<string, string>;
export type Connection = ProviderOut | IntegrationOut;

const read = (connection: Connection | undefined, provider: boolean, key: string): string => {
  if (!connection) return "";
  const source = (provider ? connection : connection.config) as Record<string, unknown>;
  return typeof source[key] === "string" ? source[key] : "";
};

/** Creates or edits a provider or integration, then tests it, so a wrong key shows up at once. */
export function ConnectionForm({
  entry,
  connection,
  onDone,
}: {
  entry: CatalogEntry;
  connection?: Connection;
  onDone: () => void;
}) {
  const retry = connection && "default_model" in connection ? (connection.config.retry_safe ?? false) : false;
  const [retrySafe, setRetrySafe] = useState(retry);
  const form = useForm<Values>({
    defaultValues: {
      name: connection?.name ?? entry.name,
      secret: "",
      ...Object.fromEntries(
        entry.fields.map((field) => [field.key, read(connection, entry.provider, field.key)]),
      ),
    },
  });
  const path = entry.provider ? "/providers" : "/integrations";
  const save = useAction(
    async (values: Values) => {
      const body = connectionBody(entry, values, connection, retrySafe);
      const saved = connection
        ? await api.patch<Connection>(`${path}/${connection.id}`, body)
        : await api.post<Connection>(path, body);
      return api.post<{ status: string; message: string }>(`${path}/${saved.id}/validate`);
    },
    {
      quiet: true,
      success: (result) => (result.status === "connected" ? result.message : `Saved. ${result.message}`),
      onSuccess: onDone,
    },
  );
  const { errors } = form.formState;
  return (
    <form
      className="space-y-4"
      autoComplete="off"
      onSubmit={form.handleSubmit((values) => save.mutate(values))}
    >
      {entry.note && <Notice>{entry.note}</Notice>}
      <Field label="Name" error={errors.name?.message}>
        <Input {...form.register("name", { required: "Enter a name." })} />
      </Field>
      {entry.fields.map((field) => (
        <Field
          key={field.key}
          label={field.label}
          optional={!field.required}
          hint={field.hint}
          error={errors[field.key]?.message}
        >
          <Input
            type={field.type ?? "text"}
            placeholder={field.placeholder}
            {...form.register(field.key, {
              required: field.required && `Enter the ${field.label.toLowerCase()}.`,
            })}
          />
        </Field>
      ))}
      {entry.secret && (
        <Field
          label={entry.secret.label}
          optional={!entry.secret.required || connection !== undefined}
          hint={
            connection?.secret_hint
              ? `Stored: ${connection.secret_hint}. Leave empty to keep it.`
              : (entry.secret.hint ?? "Encrypted before it is stored, and never shown again.")
          }
          error={errors.secret?.message}
        >
          <Input
            type="password"
            autoComplete="new-password"
            {...form.register("secret", {
              required:
                entry.secret.required && !connection && `Enter the ${entry.secret.label.toLowerCase()}.`,
            })}
          />
        </Field>
      )}
      {entry.kind === "http" && (
        <label className="flex items-start gap-3 text-[13px]">
          <Switch checked={retrySafe} onCheckedChange={setRetrySafe} />
          <span>
            Safe to retry
            <span className="block text-ink-2">
              Repeats a request after a timeout or server error. Turn on only if a repeated request cannot,
              for example, issue a refund twice.
            </span>
          </span>
        </label>
      )}
      <FormError>{save.error?.message}</FormError>
      <DialogActions>
        <Button type="submit" variant="primary" pending={save.isPending}>
          Save and test
        </Button>
      </DialogActions>
    </form>
  );
}

export function connectionBody(
  entry: CatalogEntry,
  values: Values,
  connection?: Connection,
  retrySafe = false,
) {
  const secret = values.secret ? { secret: values.secret } : {};
  const fields = Object.fromEntries(
    entry.fields.map((field) => [field.key, values[field.key]?.trim() || null]),
  );
  const kind = connection ? {} : { kind: entry.kind };
  if (entry.provider)
    return {
      ...kind,
      name: values.name,
      ...fields,
      ...secret,
      config: { prices: {}, ...connection?.config, retry_safe: retrySafe },
    };
  // Settings without a field here, such as the MCP allowlist, are kept. Empty ones fall back to the server's default.
  const config = Object.fromEntries(
    Object.entries({ ...connection?.config, ...fields }).filter(([, value]) => value !== null),
  );
  return { ...kind, name: values.name, config, ...secret };
}
