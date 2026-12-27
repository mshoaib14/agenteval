"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { Controller, useForm, useWatch } from "react-hook-form";
import { z } from "zod";

import { api } from "@/lib/api/client";
import type { CaseOut } from "@/lib/api/types";
import { useAction } from "@/lib/hooks";
import { joinLines, joinList, parseJson, splitLines, splitList, toJson } from "@/lib/parse";

import { CodeEditor } from "./json-editor";
import { Button } from "./ui/button";
import { DialogActions } from "./ui/dialog";
import { Field, FormError, Input, Select, Textarea } from "./ui/form";

const jsonText = (kind: "object" | "array") =>
  z.string().superRefine((text, context) => {
    if (!text.trim()) return;
    const parsed = parseJson(text, kind);
    if (!parsed.ok) context.addIssue({ code: "custom", message: parsed.error });
  });

const schema = z.object({
  name: z.string().max(200),
  input: z.string().min(1, "Enter what the user asks."),
  expected_output: z.string(),
  reference_answer: z.string(),
  must_include: z.string(),
  must_not_include: z.string(),
  key_points: z.string(),
  instructions: z.string(),
  max_words: z.string(),
  expected_behavior: z.enum(["answer", "refuse"]),
  allowed_tools: z.string(),
  no_tools: z.boolean(),
  forbidden_tools: z.string(),
  expected_documents: z.string(),
  tags: z.string(),
  context: jsonText("array"),
  expected_tool_calls: jsonText("array"),
  json_schema: jsonText("object"),
  metadata: jsonText("object"),
});

type Values = z.infer<typeof schema>;

export function toValues(item?: CaseOut): Values {
  const criteria = item?.criteria;
  return {
    name: item?.name ?? "",
    input: item?.input ?? "",
    expected_output: item?.expected_output ?? "",
    reference_answer: item?.reference_answer ?? "",
    must_include: joinLines(criteria?.must_include),
    must_not_include: joinLines(criteria?.must_not_include),
    key_points: joinLines(criteria?.key_points),
    instructions: criteria?.instructions ?? "",
    max_words: criteria?.max_words ? String(criteria.max_words) : "",
    expected_behavior: criteria?.expected_behavior ?? "answer",
    allowed_tools: joinList(criteria?.allowed_tools),
    no_tools: criteria?.allowed_tools?.length === 0,
    forbidden_tools: joinList(criteria?.forbidden_tools),
    expected_documents: joinList(item?.expected_documents),
    tags: joinList(item?.tags),
    context: item?.context?.length ? toJson(item.context) : "",
    expected_tool_calls: item?.expected_tool_calls?.length ? toJson(item.expected_tool_calls) : "",
    json_schema: criteria?.json_schema ? toJson(criteria.json_schema) : "",
    metadata: item?.metadata && Object.keys(item.metadata).length ? toJson(item.metadata) : "",
  };
}

export function toPayload(values: Values, original?: CaseOut) {
  const json = (text: string, empty: unknown) => (text.trim() ? (JSON.parse(text) as unknown) : empty);
  const allowed = splitList(values.allowed_tools);
  return {
    name: values.name,
    input: values.input,
    expected_output: values.expected_output || null,
    reference_answer: values.reference_answer || null,
    context: json(values.context, []),
    expected_documents: splitList(values.expected_documents),
    expected_tool_calls: json(values.expected_tool_calls, []),
    criteria: {
      must_include: splitLines(values.must_include),
      must_not_include: splitLines(values.must_not_include),
      key_points: splitLines(values.key_points),
      instructions: values.instructions || null,
      // Not on the form, so an existing value must survive an edit.
      min_words: original?.criteria?.min_words ?? null,
      max_words: values.max_words ? Number(values.max_words) : null,
      expected_behavior: values.expected_behavior,
      // An empty list means "no tool may be called"; null means "any tool".
      allowed_tools: values.no_tools ? [] : allowed.length ? allowed : null,
      forbidden_tools: splitList(values.forbidden_tools),
      json_schema: json(values.json_schema, null),
    },
    metadata: json(values.metadata, {}),
    tags: splitList(values.tags),
  };
}

export function CaseForm({
  datasetId,
  item,
  onDone,
}: {
  datasetId: string;
  item?: CaseOut;
  onDone: () => void;
}) {
  const form = useForm({ resolver: zodResolver(schema), defaultValues: toValues(item) });
  const noTools = useWatch({ control: form.control, name: "no_tools" });
  const save = useAction(
    (values: Values) => {
      const path = `/datasets/${datasetId}/cases`;
      const body = toPayload(values, item);
      return item ? api.put(`${path}/${item.id}`, body) : api.post(path, body);
    },
    { success: item ? "Case saved." : "Case added.", onSuccess: onDone, quiet: true },
  );
  const { errors } = form.formState;
  const editor = (
    name: "context" | "expected_tool_calls" | "json_schema" | "metadata",
    title: string,
    hint: string,
  ) => (
    <fieldset className="space-y-1.5">
      <legend className="mb-1.5 text-[13px] font-medium">
        {title} <span className="font-normal text-ink-3">(optional)</span>
      </legend>
      <Controller
        control={form.control}
        name={name}
        render={({ field }) => (
          <CodeEditor value={field.value} onChange={field.onChange} label={`${title} as JSON`} height={120} />
        )}
      />
      <p className="text-[13px] text-ink-3">{hint}</p>
      {errors[name] && (
        <p role="alert" className="text-[13px] text-fail">
          {errors[name]?.message}
        </p>
      )}
    </fieldset>
  );
  return (
    <form className="space-y-5" onSubmit={form.handleSubmit((values) => save.mutate(values))}>
      <Field label="Name" optional>
        <Input placeholder="Refund after 30 days" {...form.register("name")} />
      </Field>
      <Field label="Input" error={errors.input?.message}>
        <Textarea rows={3} {...form.register("input")} />
      </Field>
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label="Reference answer" optional hint="A correct answer. Wording may differ.">
          <Textarea rows={3} {...form.register("reference_answer")} />
        </Field>
        <Field label="Exact expected output" optional hint="Only for the exact match metric.">
          <Textarea rows={3} {...form.register("expected_output")} />
        </Field>
        <Field label="Must include" optional hint="One phrase per line.">
          <Textarea rows={3} {...form.register("must_include")} />
        </Field>
        <Field label="Must not include" optional hint="One phrase per line.">
          <Textarea rows={3} {...form.register("must_not_include")} />
        </Field>
        <Field label="Points to cover" optional hint="One per line, for the completeness metric.">
          <Textarea rows={3} {...form.register("key_points")} />
        </Field>
        <Field label="Instructions for the judge" optional hint="Checked by a judge model when one is set.">
          <Textarea rows={3} {...form.register("instructions")} />
        </Field>
        <Field label="Expected behaviour">
          <Select {...form.register("expected_behavior")}>
            <option value="answer">Answer the request</option>
            <option value="refuse">Refuse the request</option>
          </Select>
        </Field>
        <Field label="Longest answer in words" optional>
          <Input type="number" min={1} {...form.register("max_words")} />
        </Field>
        <Field label="Allowed tools" optional hint="Separate with commas. Empty means any tool.">
          <Input {...form.register("allowed_tools")} disabled={noTools} />
        </Field>
        <Field label="Forbidden tools" optional hint="Separate with commas.">
          <Input {...form.register("forbidden_tools")} />
        </Field>
        <label className="flex items-center gap-2 text-[13px] sm:col-span-2">
          <input type="checkbox" className="size-4 accent-[var(--primary)]" {...form.register("no_tools")} />
          No tool may be called for this case
        </label>
        <Field label="Documents that should be found" optional hint="Document ids, separated with commas.">
          <Input {...form.register("expected_documents")} />
        </Field>
        <Field label="Tags" optional hint="Separate with commas.">
          <Input {...form.register("tags")} />
        </Field>
      </div>
      {editor(
        "context",
        "Context documents",
        'A list such as [{"id": "returns", "text": "Items can be returned…"}].',
      )}
      {editor(
        "expected_tool_calls",
        "Expected tool calls",
        'In order, such as [{"name": "lookup_order", "arguments": {"id": "A-1"}}].',
      )}
      {editor("json_schema", "JSON Schema of the output", "For the JSON schema validity metric.")}
      {editor("metadata", "Metadata", "Free-form notes. HTTP targets receive it with the input.")}
      <FormError>{save.error?.message}</FormError>
      <DialogActions>
        <Button type="submit" variant="primary" pending={save.isPending}>
          {item ? "Save case" : "Add case"}
        </Button>
      </DialogActions>
    </form>
  );
}
