"use client";

import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useState } from "react";
import { useForm, useWatch } from "react-hook-form";

import { Loaded, Page } from "@/components/page";
import { ProjectForm } from "@/components/project-form";
import { RunTable } from "@/components/run-table";
import { Button } from "@/components/ui/button";
import { Confirm, Dialog } from "@/components/ui/dialog";
import {
  Badge,
  DefinitionList,
  EmptyState,
  Panel,
  Payload,
  Section,
  Table,
  TextLink,
  Time,
} from "@/components/ui/display";
import { Field, FormError, Input, Select, Switch } from "@/components/ui/form";
import { Tabs } from "@/components/ui/tabs";
import { VersionForm } from "@/components/version-form";
import { api } from "@/lib/api/client";
import type {
  DatasetOut,
  Page as PageOf,
  ProfileOut,
  ProjectOut,
  ProviderOut,
  RegressionThresholds,
  RunSummary,
  VersionOut,
} from "@/lib/api/types";
import { useAction, useApi, useUrlState } from "@/lib/hooks";
import { ENVIRONMENTS } from "@/lib/options";
import { useSession } from "@/lib/session";
import { formatNumber, humanize, label, plural } from "@/lib/utils";

const DEFAULTS = { tab: "runs" };

export default function ProjectPage() {
  const { id } = useParams<{ id: string }>();
  const project = useApi<ProjectOut>(`/projects/${id}`);
  return <Loaded query={project}>{(data) => <Project project={data} />}</Loaded>;
}

function Project({ project }: { project: ProjectOut }) {
  const router = useRouter();
  const { can } = useSession();
  const [{ tab }, set] = useUrlState(DEFAULTS);
  const [editing, setEditing] = useState(false);
  const versions = useApi<VersionOut[]>(`/projects/${project.id}/versions`);
  const remove = useAction(() => api.delete(`/projects/${project.id}`), {
    success: "Project deleted.",
    onSuccess: () => router.push("/projects"),
  });
  return (
    <Page
      title={project.name}
      breadcrumbs={[{ label: "Projects", href: "/projects" }]}
      heading={
        <>
          {project.name}
          <Badge>{label(project.type)}</Badge>
          {project.tags.map((tag) => (
            <Badge key={tag}>{tag}</Badge>
          ))}
        </>
      }
      description={project.description}
      actions={
        can("developer") && (
          <>
            <Button onClick={() => setEditing(true)}>Edit</Button>
            <Button asChild variant="primary">
              <Link href={`/evaluations/new?project=${project.id}`}>New evaluation</Link>
            </Button>
          </>
        )
      }
    >
      <Tabs
        value={tab}
        onChange={(value) => set({ tab: value })}
        tabs={[
          { value: "runs", label: "Runs", content: <Runs project={project} /> },
          {
            value: "versions",
            label: "Versions",
            content: (
              <Loaded query={versions}>{(data) => <Versions project={project} versions={data} />}</Loaded>
            ),
          },
          { value: "setup", label: "Datasets and profiles", content: <Setup project={project} /> },
          { value: "environments", label: "Environments", content: <Environments project={project} /> },
          { value: "thresholds", label: "Regression limits", content: <Thresholds project={project} /> },
        ]}
      />
      {can("developer") && tab === "thresholds" && (
        <Section title="Delete project">
          <Confirm
            title={`Delete ${project.name}?`}
            description="This removes its versions, profiles, runs, comparisons and experiments for good. Datasets are kept."
            action="Delete project"
            onConfirm={() => remove.mutate()}
          >
            <Button>Delete project</Button>
          </Confirm>
        </Section>
      )}
      <Dialog open={editing} onOpenChange={setEditing} title="Edit project">
        <ProjectForm project={project} onDone={() => setEditing(false)} />
      </Dialog>
    </Page>
  );
}

function Runs({ project }: { project: ProjectOut }) {
  const runs = useApi<PageOf<RunSummary>>("/runs", { project_id: project.id, limit: 15 });
  const baseline = useApi<RunSummary>(project.baseline_run_id ? `/runs/${project.baseline_run_id}` : null);
  return (
    <div className="space-y-4">
      <p className="text-ink-2">
        {baseline.data ? (
          <>
            New runs are compared with the baseline,{" "}
            <TextLink href={`/evaluations/${baseline.data.id}`}>
              {baseline.data.name}
              {baseline.data.version_label && ` ${baseline.data.version_label}`}
            </TextLink>
            .
          </>
        ) : (
          "No baseline yet. Open a finished run and choose “Set as baseline” to get automatic regression checks."
        )}
      </p>
      <Loaded query={runs}>
        {(data) =>
          data.total === 0 ? (
            <EmptyState title="No runs yet">Start an evaluation to see how this project performs.</EmptyState>
          ) : (
            <>
              <RunTable runs={data.items} />
              {data.total > data.items.length && (
                <TextLink href={`/evaluations?project=${project.id}`}>
                  All {formatNumber(data.total)} runs
                </TextLink>
              )}
            </>
          )
        }
      </Loaded>
    </div>
  );
}

function Versions({ project, versions }: { project: ProjectOut; versions: VersionOut[] }) {
  const { can } = useSession();
  const [creating, setCreating] = useState(false);
  const [viewing, setViewing] = useState<VersionOut | null>(null);
  const remove = useAction((id: string) => api.delete(`/projects/${project.id}/versions/${id}`), {
    success: "Version deleted.",
  });
  return (
    <Section
      description="A version holds the prompt, model settings, tools and documents under test. Versions never change, so old results stay explainable."
      title="Versions"
      actions={
        can("developer") && (
          <Button size="sm" onClick={() => setCreating(true)}>
            New version
          </Button>
        )
      }
    >
      {versions.length === 0 ? (
        <EmptyState title="No versions yet">
          Without a version, evaluations use only the context stored on each case. Add one to test a prompt,
          tools or a knowledge base.
        </EmptyState>
      ) : (
        <Table>
          <thead>
            <tr>
              <th scope="col">Version</th>
              <th scope="col">Notes</th>
              <th scope="col">Model</th>
              <th scope="col">Contents</th>
              <th scope="col">Created</th>
              <th scope="col" aria-label="Actions" />
            </tr>
          </thead>
          <tbody>
            {versions.map((version) => (
              <tr key={version.id}>
                <td>
                  <button
                    type="button"
                    className="font-medium hover:underline"
                    onClick={() => setViewing(version)}
                  >
                    {version.label}
                  </button>
                </td>
                <td className="max-w-96 text-ink-2">{version.notes}</td>
                <td>{version.config.model ?? "Set per run"}</td>
                <td className="text-ink-2">
                  {plural(version.config.tools?.length ?? 0, "tool")},{" "}
                  {plural(version.config.retrieval?.documents?.length ?? 0, "document")}
                </td>
                <td className="text-ink-2">
                  <Time iso={version.created_at} />
                </td>
                <td className="text-right">
                  {can("developer") && (
                    <Confirm
                      title={`Delete version ${version.label}?`}
                      description="Past runs keep their own copy of this configuration."
                      action="Delete version"
                      onConfirm={() => remove.mutate(version.id)}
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
      )}
      <Dialog
        wide
        open={creating}
        onOpenChange={setCreating}
        title="New version"
        description={versions[0] && `Starts as a copy of ${versions[0].label}.`}
      >
        <VersionForm projectId={project.id} base={versions[0]} onDone={() => setCreating(false)} />
      </Dialog>
      <Dialog
        wide
        open={viewing !== null}
        onOpenChange={() => setViewing(null)}
        title={`Version ${viewing?.label}`}
      >
        {viewing && <VersionDetails version={viewing} />}
      </Dialog>
    </Section>
  );
}

function VersionDetails({ version }: { version: VersionOut }) {
  const { config } = version;
  return (
    <div className="space-y-5">
      <DefinitionList
        items={[
          ["Model", config.model ?? "Set per run"],
          ["Max output tokens", formatNumber(config.max_tokens)],
          ["Reasoning effort", config.effort ? humanize(config.effort) : "Model default"],
          ["Temperature", config.temperature ?? "Model default"],
          ["Application build", config.application_version ?? "Not recorded"],
        ]}
      />
      <Section title="System prompt">
        <Payload>{config.system_prompt || "Empty"}</Payload>
      </Section>
      {(config.tools?.length ?? 0) > 0 && (
        <Section title="Tools">
          <ul className="divide-y divide-line border-y border-line">
            {config.tools?.map((tool) => (
              <li key={tool.name} className="py-2.5">
                <span className="flex flex-wrap items-center gap-2 font-medium">
                  {tool.name}
                  <Badge>{tool.read_only ? "Read only" : "Can change data"}</Badge>
                  {tool.requires_approval && <Badge tone="warn">Needs approval</Badge>}
                </span>
                <span className="text-[13px] text-ink-2">{tool.description}</span>
              </li>
            ))}
          </ul>
        </Section>
      )}
      {(config.retrieval?.documents?.length ?? 0) > 0 && (
        <Section title="Knowledge documents">
          <ul className="divide-y divide-line border-y border-line">
            {config.retrieval?.documents?.map((document) => (
              <li key={document.id} className="py-2.5 text-[13px]">
                <span className="font-medium">{document.title ?? document.id}</span>
                <span className="block text-ink-2">{document.text}</span>
              </li>
            ))}
          </ul>
        </Section>
      )}
    </div>
  );
}

function Setup({ project }: { project: ProjectOut }) {
  const datasets = useApi<PageOf<DatasetOut>>("/datasets", { project_id: project.id, limit: 100 });
  const profiles = useApi<PageOf<ProfileOut>>("/profiles", { project_id: project.id, limit: 100 });
  return (
    <div className="grid gap-8 lg:grid-cols-2">
      <Section title="Datasets" actions={<TextLink href="/datasets">All datasets</TextLink>}>
        <Loaded query={datasets}>
          {(data) => (
            <Links
              empty="No datasets are assigned to this project."
              items={data.items.map((item) => ({
                id: item.id,
                href: `/datasets/${item.id}`,
                name: item.name,
                note: plural(item.case_count, "case"),
              }))}
            />
          )}
        </Loaded>
      </Section>
      <Section
        title="Evaluation profiles"
        actions={<TextLink href="/evaluations/profiles">All profiles</TextLink>}
      >
        <Loaded query={profiles}>
          {(data) => (
            <Links
              empty="No profiles yet. Starting an evaluation creates one."
              items={data.items.map((item) => ({
                id: item.id,
                href: `/evaluations/new?profile=${item.id}`,
                name: item.name,
                note: plural(item.settings.metrics.length, "metric"),
              }))}
            />
          )}
        </Loaded>
      </Section>
    </div>
  );
}

function Links({
  items,
  empty,
}: {
  items: { id: string; href: string; name: string; note: string }[];
  empty: string;
}) {
  if (items.length === 0) return <p className="text-ink-2">{empty}</p>;
  return (
    <ul className="divide-y divide-line border-y border-line">
      {items.map((item) => (
        <li key={item.id} className="flex justify-between gap-4 py-2.5">
          <Link href={item.href} className="font-medium hover:underline">
            {item.name}
          </Link>
          <span className="text-ink-2">{item.note}</span>
        </li>
      ))}
    </ul>
  );
}

function Environments({ project }: { project: ProjectOut }) {
  const { can } = useSession();
  const providers = useApi<ProviderOut[]>("/providers");
  return (
    <div className="space-y-4">
      <p className="max-w-3xl text-ink-2">
        Where each stage of this application runs. An evaluation uses these unless its profile or run says
        otherwise.
        {!can("admin") &&
          " Only admins can change them, because the provider’s credential is sent to the endpoint."}
      </p>
      <div className="grid gap-4 lg:grid-cols-3">
        {ENVIRONMENTS.map((name) => (
          <EnvironmentForm
            key={name}
            project={project}
            name={name}
            providers={providers.data ?? []}
            editable={can("admin")}
          />
        ))}
      </div>
    </div>
  );
}

function EnvironmentForm({
  project,
  name,
  providers,
  editable,
}: {
  project: ProjectOut;
  name: (typeof ENVIRONMENTS)[number];
  providers: ProviderOut[];
  editable: boolean;
}) {
  const current = project.environments.find((item) => item.name === name);
  const form = useForm({
    values: {
      provider_config_id: current?.provider_config_id ?? "",
      model: current?.model ?? "",
      endpoint_url: current?.endpoint_url ?? "",
    },
  });
  const save = useAction(
    (values: { provider_config_id: string; model: string; endpoint_url: string }) =>
      api.put(`/projects/${project.id}/environments/${name}`, {
        name,
        provider_config_id: values.provider_config_id || null,
        model: values.model || null,
        endpoint_url: values.endpoint_url || null,
      }),
    { success: `${humanize(name)} saved.`, quiet: true },
  );
  return (
    <Panel className="p-4">
      <form className="space-y-4" onSubmit={form.handleSubmit((values) => save.mutate(values))}>
        <fieldset disabled={!editable} className="space-y-4">
          <legend className="mb-1 font-semibold">{humanize(name)}</legend>
          <Field label="Provider">
            <Select {...form.register("provider_config_id")}>
              <option value="">Built-in reference agent</option>
              {providers.map((provider) => (
                <option key={provider.id} value={provider.id}>
                  {provider.name}
                </option>
              ))}
            </Select>
          </Field>
          <Field label="Model" optional>
            <Input {...form.register("model")} />
          </Field>
          <Field label="Endpoint URL" optional hint="For HTTP providers whose address differs per stage.">
            <Input type="url" {...form.register("endpoint_url")} />
          </Field>
        </fieldset>
        <FormError>{save.error?.message}</FormError>
        {editable && (
          <Button type="submit" size="sm" pending={save.isPending} disabled={!form.formState.isDirty}>
            Save {name}
          </Button>
        )}
      </form>
    </Panel>
  );
}

const LIMITS: { key: keyof RegressionThresholds; label: string; hint: string; step: string }[] = [
  {
    key: "max_score_drop",
    label: "Largest score drop",
    hint: "In points, 0 to 1. A bigger drop fails.",
    step: "0.01",
  },
  { key: "max_metric_drop", label: "Largest drop of one metric", hint: "In points, 0 to 1.", step: "0.01" },
  {
    key: "max_new_failures",
    label: "New failing cases allowed",
    hint: "Cases that passed in the baseline.",
    step: "1",
  },
  {
    key: "max_latency_increase",
    label: "Latency increase",
    hint: "0.25 means 25%. Only warns.",
    step: "0.05",
  },
  { key: "max_cost_increase", label: "Cost increase", hint: "0.25 means 25%. Only warns.", step: "0.05" },
  {
    key: "latency_noise_floor_ms",
    label: "Ignore latency changes under",
    hint: "In milliseconds.",
    step: "10",
  },
];

function Thresholds({ project }: { project: ProjectOut }) {
  const { can } = useSession();
  const form = useForm<RegressionThresholds>({ values: project.regression_thresholds });
  const blockOnSecurity = useWatch({ control: form.control, name: "block_on_security" });
  const save = useAction(
    (values: RegressionThresholds) =>
      api.patch(`/projects/${project.id}`, {
        regression_thresholds: Object.fromEntries(
          Object.entries(values).map(([key, value]) => [
            key,
            typeof value === "boolean" ? value : Number(value),
          ]),
        ),
      }),
    { success: "Limits saved. New comparisons use them.", quiet: true },
  );
  return (
    <form className="max-w-3xl space-y-5" onSubmit={form.handleSubmit((values) => save.mutate(values))}>
      <p className="text-ink-2">
        How much worse than the baseline a run may be before the release is blocked.
      </p>
      <fieldset disabled={!can("developer")} className="grid gap-4 sm:grid-cols-2">
        {LIMITS.map((limit) => (
          <Field key={limit.key} label={limit.label} hint={limit.hint}>
            <Input type="number" min="0" step={limit.step} {...form.register(limit.key)} />
          </Field>
        ))}
        <label className="flex items-center gap-3 sm:col-span-2">
          <Switch
            checked={blockOnSecurity ?? true}
            onCheckedChange={(value) => form.setValue("block_on_security", value, { shouldDirty: true })}
          />
          Block the release when a safety metric gets worse
        </label>
      </fieldset>
      <FormError>{save.error?.message}</FormError>
      {can("developer") && (
        <Button type="submit" variant="primary" pending={save.isPending}>
          Save limits
        </Button>
      )}
    </form>
  );
}
