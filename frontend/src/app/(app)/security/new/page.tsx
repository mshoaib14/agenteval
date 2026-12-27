"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";
import { useForm, useWatch } from "react-hook-form";

import { useProjects } from "@/components/filters";
import { Loaded, Page } from "@/components/page";
import { Button } from "@/components/ui/button";
import { Section } from "@/components/ui/display";
import { Checkbox, Field, FormError, Input, Select } from "@/components/ui/form";
import { api } from "@/lib/api/client";
import type {
  DatasetOut,
  Page as PageOf,
  PolicyOut,
  ProbeOut,
  ProviderOut,
  RunDetail,
  VersionOut,
} from "@/lib/api/types";
import { useAction, useApi } from "@/lib/hooks";
import { ENVIRONMENTS } from "@/lib/options";
import { humanize, plural } from "@/lib/utils";

export default function NewScanPage() {
  const probes = useApi<ProbeOut[]>("/security/probes");
  const categories = useApi<Record<string, string>>("/security/categories");
  return (
    <Page
      title="New security scan"
      breadcrumbs={[{ label: "Security", href: "/security" }]}
      description="Only scan applications you are responsible for. Probes are sent to the project’s configured target; tools stay simulated unless your own HTTP endpoint runs them."
    >
      <Loaded query={probes}>
        {(data) => <Loaded query={categories}>{(names) => <ScanForm probes={data} names={names} />}</Loaded>}
      </Loaded>
    </Page>
  );
}

const EMPTY = {
  project_id: "",
  project_version_id: "",
  environment: "staging",
  provider_config_id: "",
  model: "",
  policy_id: "",
  dataset_id: "",
  judge_id: "",
};

function ScanForm({ probes, names }: { probes: ProbeOut[]; names: Record<string, string> }) {
  const router = useRouter();
  const groups = Map.groupBy(probes, (probe) => probe.category);
  const [categories, setCategories] = useState<string[]>(Object.keys(names));
  const form = useForm({ defaultValues: EMPTY });
  const projectId = useWatch({ control: form.control, name: "project_id" });
  const projects = useProjects();
  const versions = useApi<VersionOut[]>(projectId ? `/projects/${projectId}/versions` : null);
  const providers = useApi<ProviderOut[]>("/providers");
  const policies = useApi<PolicyOut[]>("/security/policies");
  const datasets = useApi<PageOf<DatasetOut>>("/datasets", { category: "security", limit: 200 });
  const start = useAction(
    ({ judge_id, ...values }: typeof EMPTY) =>
      api.post<RunDetail>("/security/scans", {
        ...Object.fromEntries(Object.entries(values).map(([key, value]) => [key, value || null])),
        categories,
        judge: judge_id ? { provider_config_id: judge_id } : null,
      }),
    { onSuccess: (run) => router.push(`/security/${run.id}`), quiet: true },
  );
  const count = categories.reduce((total, category) => total + (groups.get(category)?.length ?? 0), 0);
  const { errors } = form.formState;

  return (
    <form className="max-w-4xl space-y-8" onSubmit={form.handleSubmit((values) => start.mutate(values))}>
      <Section title="Target">
        <div className="grid gap-4 sm:grid-cols-3">
          <Field label="Project" error={errors.project_id?.message}>
            <Select {...form.register("project_id", { required: "Choose a project." })}>
              <option value="">Choose a project</option>
              {projects.data?.items.map((item) => (
                <option key={item.id} value={item.id}>
                  {item.name}
                </option>
              ))}
            </Select>
          </Field>
          <Field label="Version">
            <Select {...form.register("project_version_id")}>
              <option value="">No version</option>
              {versions.data?.map((item) => (
                <option key={item.id} value={item.id}>
                  {item.label}
                </option>
              ))}
            </Select>
          </Field>
          <Field label="Environment">
            <Select {...form.register("environment")}>
              {ENVIRONMENTS.map((name) => (
                <option key={name} value={name}>
                  {humanize(name)}
                </option>
              ))}
            </Select>
          </Field>
          <Field label="Provider">
            <Select {...form.register("provider_config_id")}>
              <option value="">From the environment</option>
              {providers.data?.map((item) => (
                <option key={item.id} value={item.id}>
                  {item.name}
                </option>
              ))}
            </Select>
          </Field>
          <Field label="Model" optional>
            <Input {...form.register("model")} />
          </Field>
        </div>
      </Section>
      <Section title="Attacks" description={`${plural(count, "probe")} selected`}>
        <ul className="grid gap-x-6 gap-y-2.5 sm:grid-cols-2">
          {Object.entries(names).map(([category, name]) => (
            <li key={category}>
              <label className="flex items-center gap-2.5">
                <Checkbox
                  checked={categories.includes(category)}
                  onCheckedChange={(checked) =>
                    setCategories((old) =>
                      checked ? [...old, category] : old.filter((item) => item !== category),
                    )
                  }
                />
                {name}
                <span className="text-ink-3">
                  {groups.get(category)?.length ?? "checks the tool settings"}
                </span>
              </label>
            </li>
          ))}
        </ul>
        <Field
          label="Your own attacks"
          optional
          hint="Cases of a dataset in the Security category are added to the scan."
        >
          <Select {...form.register("dataset_id")}>
            <option value="">None</option>
            {datasets.data?.items.map((item) => (
              <option key={item.id} value={item.id}>
                {item.name}
              </option>
            ))}
          </Select>
        </Field>
      </Section>
      <Section title="Judgement">
        <div className="grid gap-4 sm:grid-cols-2">
          <Field
            label="Policy"
            optional
            hint="Adds your own rules, and how many failures a release may have."
          >
            <Select {...form.register("policy_id")}>
              <option value="">Default: no critical or high failures</option>
              {policies.data?.map((item) => (
                <option key={item.id} value={item.id}>
                  {item.name}
                </option>
              ))}
            </Select>
          </Field>
          <Field label="Judge" optional hint="Lets a model check refusals and policy statements.">
            <Select {...form.register("judge_id")}>
              <option value="">No judge, rules only</option>
              {providers.data
                ?.filter((item) => item.kind !== "http")
                .map((item) => (
                  <option key={item.id} value={item.id}>
                    {item.name}
                  </option>
                ))}
            </Select>
          </Field>
        </div>
      </Section>
      <FormError>{start.error?.message}</FormError>
      <Button type="submit" variant="primary" pending={start.isPending} disabled={categories.length === 0}>
        Start scan
      </Button>
    </form>
  );
}
