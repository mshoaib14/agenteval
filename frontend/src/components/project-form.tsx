"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { useForm } from "react-hook-form";
import { z } from "zod";

import { api } from "@/lib/api/client";
import type { ProjectOut } from "@/lib/api/types";
import { useAction } from "@/lib/hooks";
import { PROJECT_TYPES } from "@/lib/options";
import { joinList, splitList } from "@/lib/parse";
import { label } from "@/lib/utils";

import { Button } from "./ui/button";
import { DialogActions } from "./ui/dialog";
import { Field, FormError, Input, Select, Textarea } from "./ui/form";

const schema = z.object({
  name: z.string().trim().min(1, "Enter a name.").max(160),
  description: z.string().max(2000),
  type: z.enum(PROJECT_TYPES),
  tags: z.string(),
});

export function ProjectForm({
  project,
  onDone,
}: {
  project?: ProjectOut;
  onDone: (project: ProjectOut) => void;
}) {
  const form = useForm({
    resolver: zodResolver(schema),
    defaultValues: {
      name: project?.name ?? "",
      description: project?.description ?? "",
      type: (project?.type ?? "llm_app") as (typeof PROJECT_TYPES)[number],
      tags: joinList(project?.tags),
    },
  });
  const save = useAction(
    ({ tags, ...values }: z.infer<typeof schema>) => {
      const body = { ...values, tags: splitList(tags) };
      return project
        ? api.patch<ProjectOut>(`/projects/${project.id}`, body)
        : api.post<ProjectOut>("/projects", body);
    },
    { success: project ? "Project saved." : "Project created.", onSuccess: onDone, quiet: true },
  );
  return (
    <form className="space-y-4" onSubmit={form.handleSubmit((values) => save.mutate(values))}>
      <Field label="Name" error={form.formState.errors.name?.message}>
        <Input {...form.register("name")} />
      </Field>
      <Field label="Type">
        <Select {...form.register("type")}>
          {PROJECT_TYPES.map((type) => (
            <option key={type} value={type}>
              {label(type)}
            </option>
          ))}
        </Select>
      </Field>
      <Field label="Description" optional error={form.formState.errors.description?.message}>
        <Textarea {...form.register("description")} />
      </Field>
      <Field label="Tags" optional hint="Separate with commas.">
        <Input {...form.register("tags")} />
      </Field>
      <FormError>{save.error?.message}</FormError>
      <DialogActions>
        <Button type="submit" variant="primary" pending={save.isPending}>
          {project ? "Save project" : "Create project"}
        </Button>
      </DialogActions>
    </form>
  );
}
