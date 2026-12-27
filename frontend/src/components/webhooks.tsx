"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { useState } from "react";
import { Controller, useForm } from "react-hook-form";
import { z } from "zod";

import { api } from "@/lib/api/client";
import type { DeliveryOut, Page as PageOf, WebhookCreated, WebhookOut } from "@/lib/api/types";
import { useAction, useApi } from "@/lib/hooks";
import { useSession } from "@/lib/session";

import { Loaded } from "./page";
import { SecretOnce } from "./secret-once";
import { StatusBadge } from "./status";
import { Button } from "./ui/button";
import { Confirm, Dialog, DialogActions } from "./ui/dialog";
import { Badge, EmptyState, Section, Table, Time } from "./ui/display";
import { Checkbox, Field, FormError, Input, Switch } from "./ui/form";

const EVENTS = [
  { value: "run.completed", name: "A run completed" },
  { value: "run.failed", name: "A run could not finish" },
  { value: "run.cancelled", name: "A run was cancelled" },
  { value: "regression.detected", name: "A run failed its comparison with the baseline" },
] as const;

export function Webhooks() {
  const { can } = useSession();
  const [open, setOpen] = useState<WebhookOut | "new" | null>(null);
  const [created, setCreated] = useState<WebhookCreated | null>(null);
  const [viewing, setViewing] = useState<WebhookOut | null>(null);
  const webhooks = useApi<WebhookOut[]>("/webhooks");
  const test = useAction((id: string) => api.post<{ message: string }>(`/webhooks/${id}/test`), {
    success: (result) => result.message,
  });
  const remove = useAction((id: string) => api.delete(`/webhooks/${id}`), { success: "Webhook deleted." });
  const close = () => {
    setOpen(null);
    setCreated(null);
  };
  return (
    <Section
      title="Webhooks"
      description="AgentEval calls your address when something happens. Every request is signed."
      actions={
        can("admin") && (
          <Button size="sm" onClick={() => setOpen("new")}>
            New webhook
          </Button>
        )
      }
    >
      <Loaded query={webhooks}>
        {(data) =>
          data.length === 0 ? (
            <EmptyState title="No webhooks yet">
              Use one to post results to chat or start your own automation.
            </EmptyState>
          ) : (
            <Table>
              <thead>
                <tr>
                  <th scope="col">Webhook</th>
                  <th scope="col">Events</th>
                  <th scope="col">State</th>
                  <th scope="col" aria-label="Actions" />
                </tr>
              </thead>
              <tbody>
                {data.map((webhook) => (
                  <tr key={webhook.id}>
                    <td className="max-w-md">
                      <span className="font-medium">{webhook.name}</span>
                      <span className="block truncate text-xs text-ink-3">{webhook.url}</span>
                    </td>
                    <td>
                      <span className="flex flex-wrap gap-1">
                        {webhook.events.map((event) => (
                          <Badge key={event}>{event}</Badge>
                        ))}
                      </span>
                    </td>
                    <td>{webhook.enabled ? "On" : "Off"}</td>
                    <td>
                      <span className="flex justify-end gap-1.5">
                        <Button size="sm" variant="ghost" onClick={() => setViewing(webhook)}>
                          Deliveries
                        </Button>
                        {can("admin") && (
                          <>
                            <Button
                              size="sm"
                              variant="ghost"
                              disabled={!webhook.enabled || test.isPending}
                              onClick={() => test.mutate(webhook.id)}
                            >
                              Send a test
                            </Button>
                            <Button size="sm" variant="ghost" onClick={() => setOpen(webhook)}>
                              Edit
                            </Button>
                            <Confirm
                              title={`Delete ${webhook.name}?`}
                              description="Its delivery history and signing secret are deleted too."
                              action="Delete webhook"
                              onConfirm={() => remove.mutate(webhook.id)}
                            >
                              <Button size="sm" variant="ghost">
                                Delete
                              </Button>
                            </Confirm>
                          </>
                        )}
                      </span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </Table>
          )
        }
      </Loaded>
      <Dialog
        open={open !== null}
        onOpenChange={close}
        title={created ? "Copy the signing secret" : open === "new" ? "New webhook" : "Edit webhook"}
      >
        {created ? (
          <SecretOnce value={created.signing_secret} onDone={close}>
            Your receiver needs it to check that requests come from AgentEval. It is not shown again.
          </SecretOnce>
        ) : (
          <WebhookForm
            webhook={open === "new" || open === null ? undefined : open}
            onDone={(saved) => ("signing_secret" in saved ? setCreated(saved) : close())}
          />
        )}
      </Dialog>
      <Dialog
        wide
        open={viewing !== null}
        onOpenChange={() => setViewing(null)}
        title={`Deliveries to ${viewing?.name}`}
        description="Failed deliveries are tried up to five times."
      >
        {viewing && <Deliveries id={viewing.id} />}
      </Dialog>
    </Section>
  );
}

const schema = z.object({
  name: z.string().trim().min(1, "Enter a name.").max(120),
  url: z.url("Enter a full address, such as https://example.com/hook."),
  events: z.array(z.string()).min(1, "Choose at least one event."),
  enabled: z.boolean(),
});

function WebhookForm({
  webhook,
  onDone,
}: {
  webhook?: WebhookOut;
  onDone: (webhook: WebhookOut | WebhookCreated) => void;
}) {
  const form = useForm<z.infer<typeof schema>>({
    resolver: zodResolver(schema),
    defaultValues: webhook ?? {
      name: "",
      url: "",
      events: ["run.completed", "regression.detected"],
      enabled: true,
    },
  });
  const save = useAction(
    (values: z.infer<typeof schema>) =>
      webhook
        ? api.put<WebhookOut>(`/webhooks/${webhook.id}`, values)
        : api.post<WebhookCreated>("/webhooks", values),
    { success: "Webhook saved.", onSuccess: onDone, quiet: true },
  );
  const { errors } = form.formState;
  return (
    <form className="space-y-4" onSubmit={form.handleSubmit((values) => save.mutate(values))}>
      <Field label="Name" error={errors.name?.message}>
        <Input {...form.register("name")} />
      </Field>
      <Field label="Address" error={errors.url?.message}>
        <Input type="url" placeholder="https://" {...form.register("url")} />
      </Field>
      <fieldset>
        <legend className="mb-2 text-[13px] font-medium">Send when</legend>
        <Controller
          control={form.control}
          name="events"
          render={({ field }) => (
            <ul className="space-y-2">
              {EVENTS.map((event) => (
                <li key={event.value}>
                  <label className="flex items-center gap-2.5">
                    <Checkbox
                      checked={field.value.includes(event.value)}
                      onCheckedChange={(checked) =>
                        field.onChange(
                          checked
                            ? [...field.value, event.value]
                            : field.value.filter((item) => item !== event.value),
                        )
                      }
                    />
                    {event.name}
                  </label>
                </li>
              ))}
            </ul>
          )}
        />
        {errors.events && (
          <p role="alert" className="mt-2 text-[13px] text-fail">
            {errors.events.message}
          </p>
        )}
      </fieldset>
      <Controller
        control={form.control}
        name="enabled"
        render={({ field }) => (
          <label className="flex items-center gap-3">
            <Switch checked={field.value} onCheckedChange={field.onChange} /> On
          </label>
        )}
      />
      <FormError>{save.error?.message}</FormError>
      <DialogActions>
        <Button type="submit" variant="primary" pending={save.isPending}>
          Save webhook
        </Button>
      </DialogActions>
    </form>
  );
}

function Deliveries({ id }: { id: string }) {
  const deliveries = useApi<PageOf<DeliveryOut>>(
    `/webhooks/${id}/deliveries`,
    { limit: 50 },
    { refetchInterval: 3000 },
  );
  return (
    <Loaded query={deliveries}>
      {(data) =>
        data.total === 0 ? (
          <p className="text-ink-2">Nothing sent yet.</p>
        ) : (
          <Table>
            <thead>
              <tr>
                <th scope="col">Event</th>
                <th scope="col">Status</th>
                <th scope="col">Attempts</th>
                <th scope="col">Answer</th>
                <th scope="col">Created</th>
              </tr>
            </thead>
            <tbody>
              {data.items.map((item) => (
                <tr key={item.id}>
                  <td>{item.event}</td>
                  <td>
                    <StatusBadge status={item.status} />
                  </td>
                  <td>{item.attempts}</td>
                  <td className="text-ink-2">{item.error ?? item.response_status}</td>
                  <td className="text-ink-2">
                    <Time iso={item.created_at} />
                  </td>
                </tr>
              ))}
            </tbody>
          </Table>
        )
      }
    </Loaded>
  );
}
