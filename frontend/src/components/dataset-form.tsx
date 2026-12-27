"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { useForm } from "react-hook-form";
import { z } from "zod";

import { api } from "@/lib/api/client";
import type { DatasetOut } from "@/lib/api/types";
import { useAction } from "@/lib/hooks";
import { CATEGORIES } from "@/lib/options";
import { joinList, splitList } from "@/lib/parse";
import { label } from "@/lib/utils";

import { useProjects } from "./filters";
import { Button } from "./ui/button";
import { DialogActions } from "./ui/dialog";
import { Field, FormError, Input, Select, Textarea } from "./ui/form";

const schema = z.object({
  name: z.string().trim().min(1, "Enter a name.").max(160),
  description: z.string().max(2000),
  category: z.enum(CATEGORIES),
  project_id: z.string(),
  tags: z.string(),
});

export function DatasetForm({
  dataset,
  onDone,
}: {
  dataset?: DatasetOut;
  onDone: (dataset: DatasetOut) => void;
}) {
  const projects = useProjects();
  const form = useForm({
    resolver: zodResolver(schema),
    defaultValues: {
      name: dataset?.name ?? "",
      description: dataset?.description ?? "",
      category: (dataset?.category ?? "general") as (typeof CATEGORIES)[number],
      project_id: dataset?.project_id ?? "",
      tags: joinList(dataset?.tags),
    },
  });
  const save = useAction(
    ({ tags, project_id, ...values }: z.infer<typeof schema>) => {
      const body = { ...values, project_id: project_id || null, tags: splitList(tags) };
      return dataset
        ? api.patch<DatasetOut>(`/datasets/${dataset.id}`, body)
        : api.post<DatasetOut>("/datasets", body);
    },
    { success: dataset ? "Dataset saved." : "Dataset created.", onSuccess: onDone, quiet: true },
  );
  return (
    <form className="space-y-4" onSubmit={form.handleSubmit((values) => save.mutate(values))}>
      <Field label="Name" error={form.formState.errors.name?.message}>
        <Input {...form.register("name")} />
      </Field>
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label="Category">
          <Select {...form.register("category")}>
            {CATEGORIES.map((category) => (
              <option key={category} value={category}>
                {label(category)}
              </option>
            ))}
          </Select>
        </Field>
        <Field label="Project">
          {/* The list loads after the form; the key applies the saved choice once it is there. */}
          <Select key={projects.isSuccess ? "ready" : "loading"} {...form.register("project_id")}>
            <option value="">Shared by all projects</option>
            {projects.data?.items.map((project) => (
              <option key={project.id} value={project.id}>
                {project.name}
              </option>
            ))}
          </Select>
        </Field>
      </div>
      <Field label="Description" optional>
        <Textarea {...form.register("description")} />
      </Field>
      <Field label="Tags" optional hint="Separate with commas.">
        <Input {...form.register("tags")} />
      </Field>
      <FormError>{save.error?.message}</FormError>
      <DialogActions>
        <Button type="submit" variant="primary" pending={save.isPending}>
          {dataset ? "Save dataset" : "Create dataset"}
        </Button>
      </DialogActions>
    </form>
  );
}
