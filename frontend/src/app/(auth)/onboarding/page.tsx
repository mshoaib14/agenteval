"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { useForm } from "react-hook-form";
import { z } from "zod";

import { Button } from "@/components/ui/button";
import { Field, FormError, Input, Select } from "@/components/ui/form";
import { api } from "@/lib/api/client";
import type { DatasetOut, ExampleDataset, MembershipOut, ProjectOut } from "@/lib/api/types";
import { useAction, useApi, useTitle } from "@/lib/hooks";
import { PROJECT_TYPES } from "@/lib/options";
import { useSession } from "@/lib/session";
import { label, plural } from "@/lib/utils";

const workspace = z.object({ name: z.string().trim().min(1, "Name your workspace.").max(160) });
const project = z.object({
  name: z.string().trim().min(1, "Name your project.").max(160),
  type: z.enum(PROJECT_TYPES),
  example: z.string(),
});

export default function OnboardingPage() {
  useTitle("Set up a workspace");
  const router = useRouter();
  const { status, addMembership } = useSession();
  const [created, setCreated] = useState(false);
  useEffect(() => {
    if (status === "signed-out") router.replace("/login?next=/onboarding");
  }, [status, router]);

  const form = useForm({ resolver: zodResolver(workspace), defaultValues: { name: "" } });
  const create = useAction(
    (body: z.infer<typeof workspace>) => api.post<MembershipOut>("/organizations", body),
    {
      onSuccess: (membership) => {
        addMembership(membership);
        setCreated(true);
      },
      quiet: true,
    },
  );

  if (created) return <FirstProject />;
  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight">Name your workspace</h1>
        <p className="mt-1 text-ink-2">
          Projects, datasets and keys belong to a workspace. Your team can join it later.
        </p>
      </div>
      <form className="space-y-4" onSubmit={form.handleSubmit((values) => create.mutate(values))}>
        <Field label="Workspace name" error={form.formState.errors.name?.message}>
          <Input autoFocus autoComplete="organization" placeholder="Acme" {...form.register("name")} />
        </Field>
        <FormError>{create.error?.message}</FormError>
        <Button type="submit" variant="primary" className="w-full" pending={create.isPending}>
          Create workspace
        </Button>
      </form>
    </div>
  );
}

function FirstProject() {
  const router = useRouter();
  const examples = useApi<ExampleDataset[]>("/datasets/examples");
  const form = useForm({
    resolver: zodResolver(project),
    defaultValues: { name: "", type: "rag_app" as const, example: "rag_qa" },
  });
  const create = useAction(
    async ({ example, ...body }: z.infer<typeof project>) => {
      const { id } = await api.post<ProjectOut>("/projects", body);
      const dataset = example
        ? await api.post<DatasetOut>("/datasets/examples", { key: example, project_id: id })
        : null;
      return { id, dataset };
    },
    {
      quiet: true,
      onSuccess: ({ id, dataset }) =>
        router.push(dataset ? `/evaluations/new?project=${id}&dataset=${dataset.id}` : `/projects/${id}`),
    },
  );
  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight">Add your first project</h1>
        <p className="mt-1 text-ink-2">
          A project is one application you test. Start with an example dataset and you can run an evaluation
          in the next step without any API key.
        </p>
      </div>
      <form className="space-y-4" onSubmit={form.handleSubmit((values) => create.mutate(values))}>
        <Field label="Project name" error={form.formState.errors.name?.message}>
          <Input autoFocus placeholder="Support assistant" {...form.register("name")} />
        </Field>
        <Field label="What are you testing?">
          <Select {...form.register("type")}>
            {PROJECT_TYPES.map((type) => (
              <option key={type} value={type}>
                {label(type)}
              </option>
            ))}
          </Select>
        </Field>
        <Field label="Example dataset">
          <Select {...form.register("example")}>
            {examples.data?.map((item) => (
              <option key={item.key} value={item.key}>
                {item.name} ({plural(item.case_count, "case")})
              </option>
            ))}
            <option value="">None, I will add my own</option>
          </Select>
        </Field>
        <FormError>{create.error?.message}</FormError>
        <div className="flex gap-2">
          <Button type="submit" variant="primary" className="flex-1" pending={create.isPending}>
            Create project
          </Button>
          <Button variant="ghost" onClick={() => router.push("/dashboard")}>
            Skip
          </Button>
        </div>
      </form>
    </div>
  );
}
