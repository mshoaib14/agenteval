"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { Controller, useForm } from "react-hook-form";
import { z } from "zod";

import { api } from "@/lib/api/client";
import type { VersionConfig, VersionOut } from "@/lib/api/types";
import { useAction } from "@/lib/hooks";
import { EFFORTS } from "@/lib/options";
import { parseJson, toJson } from "@/lib/parse";
import { humanize } from "@/lib/utils";

import { CodeEditor } from "./json-editor";
import { Button } from "./ui/button";
import { DialogActions } from "./ui/dialog";
import { Field, FormError, Input, Select, Textarea } from "./ui/form";

const json = (kind: "object" | "array") =>
  z.string().superRefine((text, context) => {
    const parsed = parseJson(text, kind);
    if (!parsed.ok) context.addIssue({ code: "custom", message: parsed.error });
  });

const schema = z.object({
  label: z.string().trim().min(1, "Enter a label, such as 1.4.0 or a commit.").max(80),
  notes: z.string().max(2000),
  system_prompt: z.string(),
  user_template: z.string().includes("{{input}}", { error: "The template must contain {{input}}." }),
  model: z.string(),
  max_tokens: z.coerce.number<string>().int().min(1).max(64_000),
  effort: z.string(),
  temperature: z
    .string()
    .refine((value) => value === "" || (Number(value) >= 0 && Number(value) <= 2), "Use 0 to 2."),
  max_steps: z.coerce.number<string>().int().min(1).max(20),
  application_version: z.string().max(120),
  tools: json("array"),
  documents: json("array"),
  top_k: z.coerce.number<string>().int().min(1).max(20),
  reference_agent: json("object"),
});

const TOOLS_HINT =
  "Each tool has a name, a description and a JSON Schema in parameters. Calls are simulated and return mock_result; nothing external runs.";

/** Versions cannot be edited, so past runs stay explainable. A change is always a new version. */
export function VersionForm({
  projectId,
  base,
  onDone,
}: {
  projectId: string;
  base?: VersionOut;
  onDone: () => void;
}) {
  const config: Partial<VersionConfig> = base?.config ?? {};
  const form = useForm({
    resolver: zodResolver(schema),
    defaultValues: {
      label: "",
      notes: "",
      system_prompt: config.system_prompt ?? "",
      user_template: config.user_template ?? "{{input}}",
      model: config.model ?? "",
      max_tokens: String(config.max_tokens ?? 4096),
      effort: config.effort ?? "",
      temperature: config.temperature == null ? "" : String(config.temperature),
      max_steps: String(config.max_steps ?? 6),
      application_version: "",
      tools: toJson(config.tools ?? []),
      documents: toJson(config.retrieval?.documents ?? []),
      top_k: String(config.retrieval?.top_k ?? 3),
      reference_agent: toJson(config.reference_agent ?? {}),
    },
  });
  const save = useAction(
    (values: z.output<typeof schema>) => {
      const documents = JSON.parse(values.documents) as unknown[];
      return api.post<VersionOut>(`/projects/${projectId}/versions`, {
        label: values.label,
        notes: values.notes,
        config: {
          system_prompt: values.system_prompt,
          user_template: values.user_template,
          model: values.model || null,
          max_tokens: values.max_tokens,
          effort: values.effort || null,
          temperature: values.temperature === "" ? null : Number(values.temperature),
          max_steps: values.max_steps,
          application_version: values.application_version || null,
          tools: JSON.parse(values.tools),
          retrieval: documents.length ? { ...config.retrieval, documents, top_k: values.top_k } : null,
          reference_agent: JSON.parse(values.reference_agent),
        },
      });
    },
    { success: "Version created.", onSuccess: onDone, quiet: true },
  );
  const { errors } = form.formState;
  const editor = (name: "tools" | "documents" | "reference_agent", label: string, height = 200) => (
    <Controller
      control={form.control}
      name={name}
      render={({ field }) => (
        <CodeEditor value={field.value} onChange={field.onChange} label={label} height={height} />
      )}
    />
  );

  return (
    <form className="space-y-5" onSubmit={form.handleSubmit((values) => save.mutate(values))}>
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label="Version label" error={errors.label?.message}>
          <Input placeholder="1.4.0" {...form.register("label")} />
        </Field>
        <Field label="Application build" optional hint="For your records, such as a commit id.">
          <Input {...form.register("application_version")} />
        </Field>
      </div>
      <Field label="What changed" optional>
        <Input {...form.register("notes")} />
      </Field>
      <Field label="System prompt" optional>
        <Textarea rows={6} className="font-mono text-[12.5px]" {...form.register("system_prompt")} />
      </Field>
      <Field
        label="User message template"
        hint="{{input}} is the case input. {{context}} is replaced by its documents."
        error={errors.user_template?.message}
      >
        <Textarea rows={2} className="font-mono text-[12.5px]" {...form.register("user_template")} />
      </Field>
      <div className="grid gap-4 sm:grid-cols-3">
        <Field label="Model" optional hint="A profile or run can override it.">
          <Input {...form.register("model")} />
        </Field>
        <Field label="Max output tokens" error={errors.max_tokens?.message}>
          <Input type="number" {...form.register("max_tokens")} />
        </Field>
        <Field label="Max tool rounds" error={errors.max_steps?.message}>
          <Input type="number" {...form.register("max_steps")} />
        </Field>
        <Field label="Reasoning effort">
          <Select {...form.register("effort")}>
            <option value="">Model default</option>
            {EFFORTS.map((effort) => (
              <option key={effort} value={effort}>
                {humanize(effort)}
              </option>
            ))}
          </Select>
        </Field>
        <Field
          label="Temperature"
          optional
          hint="OpenAI and compatible models only."
          error={errors.temperature?.message}
        >
          <Input type="number" step="0.1" {...form.register("temperature")} />
        </Field>
        <Field label="Documents to retrieve" error={errors.top_k?.message}>
          <Input type="number" {...form.register("top_k")} />
        </Field>
      </div>
      <Block title="Tools" hint={TOOLS_HINT} error={errors.tools?.message}>
        {editor("tools", "Tools as JSON")}
      </Block>
      <Block
        title="Knowledge documents"
        hint="Searched for every case. Each document has an id and a text. Leave the list empty to use the context stored on each case."
        error={errors.documents?.message}
      >
        {editor("documents", "Knowledge documents as JSON")}
      </Block>
      <details>
        <summary className="cursor-pointer text-[13px] font-medium">Built-in reference agent rules</summary>
        <div className="mt-2">
          <Block
            title=""
            hint="Only used without a provider. The reference agent follows these keyword rules; it is not a language model."
            error={errors.reference_agent?.message}
          >
            {editor("reference_agent", "Reference agent rules as JSON")}
          </Block>
        </div>
      </details>
      <FormError>{save.error?.message}</FormError>
      <DialogActions>
        <Button type="submit" variant="primary" pending={save.isPending}>
          Create version
        </Button>
      </DialogActions>
    </form>
  );
}

function Block({
  title,
  hint,
  error,
  children,
}: {
  title: string;
  hint: string;
  error?: string;
  children: React.ReactNode;
}) {
  return (
    <fieldset className="space-y-1.5">
      {title && <legend className="mb-1.5 text-[13px] font-medium">{title}</legend>}
      {children}
      <p className="text-[13px] text-ink-3">{hint}</p>
      {error && (
        <p role="alert" className="text-[13px] text-fail">
          {error}
        </p>
      )}
    </fieldset>
  );
}
