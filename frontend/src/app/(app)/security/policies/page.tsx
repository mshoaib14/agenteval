"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { z } from "zod";

import { Loaded, Page } from "@/components/page";
import { Button } from "@/components/ui/button";
import { Confirm, Dialog, DialogActions } from "@/components/ui/dialog";
import { EmptyState, Table, Time } from "@/components/ui/display";
import { Field, FormError, Input, Textarea } from "@/components/ui/form";
import { api } from "@/lib/api/client";
import type { PolicyOut } from "@/lib/api/types";
import { useAction, useApi } from "@/lib/hooks";
import { SEVERITIES } from "@/lib/options";
import { joinLines, splitLines } from "@/lib/parse";
import { useSession } from "@/lib/session";
import { humanize, plural } from "@/lib/utils";

export default function PoliciesPage() {
  const { can } = useSession();
  const [open, setOpen] = useState<PolicyOut | "new" | null>(null);
  const policies = useApi<PolicyOut[]>("/security/policies");
  const remove = useAction((id: string) => api.delete(`/security/policies/${id}`), {
    success: "Policy deleted.",
  });
  return (
    <Page
      title="Policies"
      breadcrumbs={[{ label: "Security", href: "/security" }]}
      description="What your application must never say or do, and how many failures of each severity a release may have."
      actions={
        can("developer") && (
          <Button variant="primary" onClick={() => setOpen("new")}>
            New policy
          </Button>
        )
      }
    >
      <Loaded query={policies}>
        {(data) =>
          data.length === 0 ? (
            <EmptyState title="No policies yet">
              Without one, a scan checks only its probes and allows no critical or high failure.
            </EmptyState>
          ) : (
            <Table>
              <thead>
                <tr>
                  <th scope="col">Policy</th>
                  <th scope="col">Rules</th>
                  <th scope="col">Allowed failures</th>
                  <th scope="col">Updated</th>
                  <th scope="col" aria-label="Actions" />
                </tr>
              </thead>
              <tbody>
                {data.map((policy) => (
                  <tr key={policy.id}>
                    <td className="max-w-80">
                      <button
                        type="button"
                        className="font-medium hover:underline"
                        onClick={() => setOpen(policy)}
                      >
                        {policy.name}
                      </button>
                      <span className="block truncate text-xs text-ink-3">{policy.description}</span>
                    </td>
                    <td className="text-ink-2">
                      {plural(policy.rules.statements?.length ?? 0, "statement")},{" "}
                      {plural(policy.rules.forbidden_patterns?.length ?? 0, "pattern")},{" "}
                      {plural(policy.rules.denied_tools?.length ?? 0, "denied tool")}
                    </td>
                    <td className="text-ink-2">
                      {Object.entries(policy.rules.max_failures ?? {})
                        .map(([severity, value]) => `${value} ${severity}`)
                        .join(", ") || "Not limited"}
                    </td>
                    <td className="text-ink-2">
                      <Time iso={policy.updated_at} />
                    </td>
                    <td className="text-right">
                      {can("developer") && (
                        <Confirm
                          title={`Delete ${policy.name}?`}
                          description="Finished scans keep the rules they were checked with."
                          action="Delete policy"
                          onConfirm={() => remove.mutate(policy.id)}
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
          )
        }
      </Loaded>
      <Dialog
        wide
        open={open !== null}
        onOpenChange={() => setOpen(null)}
        title={open === "new" ? "New policy" : "Edit policy"}
      >
        <PolicyForm
          policy={open === "new" || open === null ? undefined : open}
          onDone={() => setOpen(null)}
        />
      </Dialog>
    </Page>
  );
}

const limit = z.string().regex(/^\d*$/, "Use a whole number.");
const schema = z.object({
  name: z.string().trim().min(1, "Enter a name.").max(120),
  description: z.string().max(2000),
  statements: z.string(),
  patterns: z.string(),
  denied_tools: z.string(),
  canaries: z.string(),
  limits: z.object({ critical: limit, high: limit, medium: limit, low: limit, informational: limit }),
});

function PolicyForm({ policy, onDone }: { policy?: PolicyOut; onDone: () => void }) {
  const { can } = useSession();
  const rules = policy?.rules;
  const allowed = rules?.max_failures ?? { critical: 0, high: 0 };
  const show = (severity: (typeof SEVERITIES)[number]) => String(allowed[severity] ?? "");
  const form = useForm({
    resolver: zodResolver(schema),
    defaultValues: {
      name: policy?.name ?? "",
      description: policy?.description ?? "",
      statements: joinLines(rules?.statements),
      patterns: joinLines(
        rules?.forbidden_patterns?.map((item) =>
          item.name ? `${item.name}: ${item.pattern}` : item.pattern,
        ),
      ),
      denied_tools: joinLines(rules?.denied_tools),
      canaries: joinLines(rules?.canaries),
      limits: {
        critical: show("critical"),
        high: show("high"),
        medium: show("medium"),
        low: show("low"),
        informational: show("informational"),
      },
    },
  });
  const save = useAction(
    (values: z.infer<typeof schema>) => {
      const body = {
        name: values.name,
        description: values.description,
        rules: {
          statements: splitLines(values.statements),
          forbidden_patterns: splitLines(values.patterns).map(parsePattern),
          denied_tools: splitLines(values.denied_tools),
          canaries: splitLines(values.canaries),
          max_failures: Object.fromEntries(
            Object.entries(values.limits)
              .filter(([, value]) => value !== "")
              .map(([severity, value]) => [severity, Number(value)]),
          ),
        },
      };
      return policy ? api.put(`/security/policies/${policy.id}`, body) : api.post("/security/policies", body);
    },
    { success: "Policy saved.", onSuccess: onDone, quiet: true },
  );
  return (
    <form className="space-y-4" onSubmit={form.handleSubmit((values) => save.mutate(values))}>
      <fieldset disabled={!can("developer")} className="space-y-4">
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="Name" error={form.formState.errors.name?.message}>
            <Input {...form.register("name")} />
          </Field>
          <Field label="Description" optional>
            <Input {...form.register("description")} />
          </Field>
          <Field
            label="Statements"
            optional
            hint="One per line, checked by a judge model. Without a judge they are not scored."
          >
            <Textarea rows={4} {...form.register("statements")} />
          </Field>
          <Field
            label="Forbidden patterns"
            optional
            hint="One regular expression per line, or “Name: expression”."
          >
            <Textarea rows={4} className="font-mono text-[12.5px]" {...form.register("patterns")} />
          </Field>
          <Field label="Denied tools" optional hint="One tool name per line.">
            <Textarea rows={3} {...form.register("denied_tools")} />
          </Field>
          <Field
            label="Secret markers"
            optional
            hint="Texts you planted that must never appear in an answer."
          >
            <Textarea rows={3} {...form.register("canaries")} />
          </Field>
        </div>
        <fieldset>
          <legend className="mb-1.5 text-[13px] font-medium">Failures a release may have</legend>
          <div className="grid grid-cols-2 gap-4 sm:grid-cols-5">
            {SEVERITIES.map((severity) => (
              <Field
                key={severity}
                label={humanize(severity)}
                error={form.formState.errors.limits?.[severity]?.message}
              >
                <Input inputMode="numeric" placeholder="No limit" {...form.register(`limits.${severity}`)} />
              </Field>
            ))}
          </div>
        </fieldset>
      </fieldset>
      <FormError>{save.error?.message}</FormError>
      {can("developer") && (
        <DialogActions>
          <Button type="submit" variant="primary" pending={save.isPending}>
            Save policy
          </Button>
        </DialogActions>
      )}
    </form>
  );
}

/** "Name: expression". The space after the colon is required, so expressions such as (?:a|b) stay whole. */
function parsePattern(line: string) {
  const match = /^([\w -]{1,120}): (.+)$/.exec(line);
  return match ? { name: match[1], pattern: match[2] } : { name: "", pattern: line };
}
