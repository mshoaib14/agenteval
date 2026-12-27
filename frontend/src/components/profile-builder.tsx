"use client";

import { Plus, Trash2 } from "lucide-react";
import Link from "next/link";
import type { ReactNode } from "react";

import type {
  DatasetOut,
  MetricInfo,
  Page as PageOf,
  PolicyOut,
  ProjectListItem,
  ProviderOut,
  VersionOut,
} from "@/lib/api/types";
import { useApi } from "@/lib/hooks";
import { EFFORTS, ENVIRONMENTS, REFERENCE_MODELS } from "@/lib/options";
import { applyRecommended, type Draft, withMetrics } from "@/lib/profile";
import { formatNumber, humanize, label, plural } from "@/lib/utils";

import { useProjects } from "./filters";
import { Button } from "./ui/button";
import { Badge, InfoTip, Notice, Table, TextLink } from "./ui/display";
import { Checkbox, Field, Input, Select } from "./ui/form";

type Update = (change: (draft: Draft) => Draft) => void;
type Settings = Draft["settings"];

const CATEGORY_TITLES: Record<string, string> = {
  quality: "Answer quality",
  rag: "Retrieval and grounding",
  agent: "Tools and tasks",
  safety: "Safety",
  external: "From other frameworks",
};

const RATIO_METRICS = new Set(["score", "pass_rate", "error_rate", "timeout_rate"]);

function Step({ title, hint, children }: { title: string; hint?: ReactNode; children: ReactNode }) {
  return (
    <section className="grid gap-x-10 gap-y-4 border-t border-line py-6 first:border-t-0 first:pt-0 lg:grid-cols-[220px_1fr]">
      <div>
        <h2 className="font-semibold">{title}</h2>
        {hint && <p className="mt-1 text-[13px] text-ink-2">{hint}</p>}
      </div>
      <div className="min-w-0 space-y-4">{children}</div>
    </section>
  );
}

export function ProfileBuilder({ draft, update }: { draft: Draft; update: Update }) {
  const projects = useProjects();
  const project = projects.data?.items.find((item) => item.id === draft.project_id);
  const datasets = useApi<PageOf<DatasetOut>>("/datasets", { limit: 200 });
  const dataset = datasets.data?.items.find((item) => item.id === draft.dataset_id);
  const versions = useApi<VersionOut[]>(draft.project_id ? `/projects/${draft.project_id}/versions` : null);
  const providers = useApi<ProviderOut[]>("/providers");
  const metrics = useApi<MetricInfo[]>("/metrics");
  const set = <Key extends keyof Draft>(key: Key, value: Draft[Key]) =>
    update((old) => ({ ...old, [key]: value }));
  const settings = (change: Partial<Settings>) =>
    update((old) => ({ ...old, settings: { ...old.settings, ...change } }));

  // Datasets of this project first, then shared ones. Others belong to different applications.
  const choices = (datasets.data?.items ?? [])
    .filter(
      (item) => !item.project_id || item.project_id === draft.project_id || item.id === draft.dataset_id,
    )
    .sort((a, b) => Number(!a.project_id) - Number(!b.project_id));

  return (
    <div>
      <Step title="What to test" hint="The application and the version of its prompt and tools.">
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="Project">
            <Select
              value={draft.project_id}
              onChange={(event) =>
                update((old) => ({ ...old, project_id: event.target.value, project_version_id: "" }))
              }
            >
              <option value="">Choose a project</option>
              {projects.data?.items.map((item) => (
                <option key={item.id} value={item.id}>
                  {item.name}
                </option>
              ))}
            </Select>
          </Field>
          <Field
            label="Version"
            hint={
              versions.data?.length === 0
                ? "This project has no versions, so only the case context is used."
                : undefined
            }
          >
            <Select
              value={draft.project_version_id}
              onChange={(event) => set("project_version_id", event.target.value)}
              disabled={!versions.data?.length}
            >
              <option value="">No version, case context only</option>
              {versions.data?.map((item) => (
                <option key={item.id} value={item.id}>
                  {item.label}
                </option>
              ))}
            </Select>
          </Field>
        </div>
        <Field label="Dataset">
          <Select
            value={draft.dataset_id}
            onChange={(event) => {
              const next = choices.find((item) => item.id === event.target.value);
              update((old) => {
                const changed = { ...old, dataset_id: event.target.value };
                return next && old.settings.metrics.length === 0 ? applyRecommended(changed, next) : changed;
              });
            }}
          >
            <option value="">Choose a dataset</option>
            {choices.map((item) => (
              <option key={item.id} value={item.id} disabled={item.case_count === 0}>
                {item.name} ({plural(item.case_count, "case")}
                {item.project_id ? "" : ", shared"})
              </option>
            ))}
          </Select>
        </Field>
      </Step>

      <Step title="Where it runs" hint="The model or endpoint that answers the cases.">
        <Target draft={draft} set={set} project={project} providers={providers.data ?? []} />
      </Step>

      <Step
        title="Metrics"
        hint="Each case passes when all its required metrics reach their threshold. A metric without the data it needs is reported as not scored."
      >
        {dataset && (
          <Button size="sm" onClick={() => update((old) => applyRecommended(old, dataset))}>
            Use the recommended metrics for “{label(dataset.category)}”
          </Button>
        )}
        <Metrics
          all={(metrics.data ?? []).filter((item) => item.scope === "case")}
          selected={draft.settings.metrics}
          judge={draft.settings.judge !== null}
          onChange={(selection) => update((old) => withMetrics(old, selection))}
        />
        <Judge
          value={draft.settings.judge}
          providers={(providers.data ?? []).filter((item) => item.kind !== "http")}
          onChange={(judge) => settings({ judge })}
        />
        {draft.settings.metrics.some((item) => item.key === "policy_violation") && (
          <Policy
            value={draft.settings.security_policy_id}
            onChange={(id) => settings({ security_policy_id: id })}
          />
        )}
      </Step>

      <Step
        title="Release gates"
        hint="Conditions on the whole run. A failed blocking gate fails the release and the CI job."
      >
        <Gates
          gates={draft.settings.gates}
          selected={draft.settings.metrics.map((item) => item.key)}
          metrics={metrics.data ?? []}
          onChange={(gates) => settings({ gates })}
        />
      </Step>

      <Step title="Execution" hint="Limits that protect the tested system and your budget.">
        <div className="grid gap-4 sm:grid-cols-4">
          {(
            [
              ["concurrency", "Cases at once", 1, 50],
              ["timeout_seconds", "Timeout in seconds", 1, 600],
              ["max_retries", "Retries", 0, 5],
              ["backoff_seconds", "First retry after, seconds", 0, 30],
            ] as const
          ).map(([key, title, min, max]) => (
            <Field key={key} label={title}>
              <Input
                type="number"
                min={min}
                max={max}
                value={draft.settings.execution[key]}
                onChange={(event) =>
                  settings({ execution: { ...draft.settings.execution, [key]: event.target.valueAsNumber } })
                }
              />
            </Field>
          ))}
        </div>
      </Step>

      <Step title="Save as" hint="A profile keeps all of this, so you and your pipeline can run it again.">
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="Profile name">
            <Input value={draft.name} maxLength={160} onChange={(event) => set("name", event.target.value)} />
          </Field>
          <Field label="Description" optional>
            <Input value={draft.description} onChange={(event) => set("description", event.target.value)} />
          </Field>
        </div>
      </Step>
    </div>
  );
}

function Target({
  draft,
  set,
  project,
  providers,
}: {
  draft: Draft;
  set: <Key extends keyof Draft>(key: Key, value: Draft[Key]) => void;
  project: ProjectListItem | undefined;
  providers: ProviderOut[];
}) {
  const environment = project?.environments.find((item) => item.name === draft.environment);
  const inherited = providers.find((item) => item.id === environment?.provider_config_id);
  const provider = providers.find((item) => item.id === draft.provider_config_id) ?? inherited;
  return (
    <>
      <div className="grid gap-4 sm:grid-cols-3">
        <Field label="Environment">
          <Select
            value={draft.environment}
            onChange={(event) => set("environment", event.target.value as Draft["environment"])}
          >
            {ENVIRONMENTS.map((name) => (
              <option key={name} value={name}>
                {humanize(name)}
              </option>
            ))}
          </Select>
        </Field>
        <Field label="Provider">
          <Select
            value={draft.provider_config_id}
            onChange={(event) => set("provider_config_id", event.target.value)}
          >
            <option value="">
              {inherited ? `${inherited.name} (from the environment)` : "Built-in reference agent"}
            </option>
            {providers.map((item) => (
              <option key={item.id} value={item.id}>
                {item.name}
              </option>
            ))}
          </Select>
        </Field>
        <Field label="Model" optional>
          {provider ? (
            <Input
              value={draft.model}
              placeholder={provider.default_model ?? ""}
              onChange={(event) => set("model", event.target.value)}
            />
          ) : (
            <Select value={draft.model} onChange={(event) => set("model", event.target.value)}>
              <option value="">From the version or environment</option>
              {REFERENCE_MODELS.map((model) => (
                <option key={model} value={model}>
                  {model}
                </option>
              ))}
            </Select>
          )}
        </Field>
      </div>
      {!provider && (
        <Notice>
          The built-in reference agent follows keyword rules. It is not a language model, and its latency and
          cost are simulated. Use it to learn the workflow, then{" "}
          <TextLink href="/integrations">connect your own model or endpoint</TextLink>.
        </Notice>
      )}
    </>
  );
}

function Metrics({
  all,
  selected,
  judge,
  onChange,
}: {
  all: MetricInfo[];
  selected: Settings["metrics"];
  judge: boolean;
  onChange: (metrics: Settings["metrics"]) => void;
}) {
  const chosen = new Map(selected.map((item) => [item.key, item]));
  const patch = (key: string, change: Partial<Settings["metrics"][number]>) =>
    onChange(selected.map((item) => (item.key === key ? { ...item, ...change } : item)));
  return (
    <div className="space-y-2">
      {Object.entries(CATEGORY_TITLES).map(([category, title]) => {
        const items = all.filter((item) => item.category === category);
        const count = items.filter((item) => chosen.has(item.key)).length;
        if (!items.length) return null;
        return (
          <details key={category} open={count > 0} className="rounded-lg border border-line">
            <summary className="flex cursor-pointer items-center justify-between px-3.5 py-2.5 font-medium">
              {title}
              <span className="text-[13px] font-normal text-ink-3">
                {count ? `${count} of ${items.length} selected` : plural(items.length, "metric")}
              </span>
            </summary>
            <ul className="divide-y divide-line border-t border-line">
              {items.map((metric) => {
                const item = chosen.get(metric.key);
                const needsJudge = metric.methods.every((method) => method === "model");
                return (
                  <li key={metric.key} className="px-3.5 py-3">
                    <div className="flex items-start gap-3">
                      <Checkbox
                        id={`metric-${metric.key}`}
                        className="mt-0.5"
                        checked={item !== undefined}
                        disabled={!metric.available}
                        onCheckedChange={(checked) =>
                          onChange(
                            checked
                              ? [...selected, { key: metric.key }]
                              : selected.filter((m) => m.key !== metric.key),
                          )
                        }
                      />
                      <div className="min-w-0 flex-1">
                        <label htmlFor={`metric-${metric.key}`} className="font-medium">
                          {metric.name}
                        </label>{" "}
                        <InfoTip label={`About ${metric.name}`}>
                          Needs: {metric.requirements}. {metric.limitations}
                        </InfoTip>
                        <p className="text-[13px] text-ink-2">{metric.description}</p>
                        {!metric.available && (
                          <p className="text-[13px] text-warn">{metric.unavailable_reason}</p>
                        )}
                        {item && needsJudge && !judge && (
                          <p className="text-[13px] text-warn">Choose a judge below to use this metric.</p>
                        )}
                      </div>
                    </div>
                    {item && (
                      <div className="mt-3 ml-7 flex flex-wrap items-end gap-x-4 gap-y-3">
                        <Field label="Scored by" className="w-44">
                          <Select
                            value={item.method ?? "auto"}
                            onChange={(event) => patch(metric.key, { method: event.target.value as "auto" })}
                          >
                            <option value="auto">Best available</option>
                            {metric.methods.map((method) => (
                              <option key={method} value={method}>
                                {METHOD_LABELS[method]}
                              </option>
                            ))}
                          </Select>
                        </Field>
                        <Field label="Threshold" className="w-24">
                          <Input
                            type="number"
                            min={0}
                            max={1}
                            step={0.05}
                            value={item.threshold ?? metric.default_threshold}
                            onChange={(event) => patch(metric.key, { threshold: event.target.valueAsNumber })}
                          />
                        </Field>
                        <Field label="Weight" className="w-20">
                          <Input
                            type="number"
                            min={0.1}
                            step={0.5}
                            value={item.weight ?? 1}
                            onChange={(event) => patch(metric.key, { weight: event.target.valueAsNumber })}
                          />
                        </Field>
                        <label className="flex h-9 items-center gap-2 text-[13px]">
                          <Checkbox
                            checked={item.required ?? true}
                            onCheckedChange={(checked) => patch(metric.key, { required: checked === true })}
                          />
                          Required to pass
                        </label>
                      </div>
                    )}
                  </li>
                );
              })}
            </ul>
          </details>
        );
      })}
    </div>
  );
}

export const METHOD_LABELS: Record<string, string> = {
  deterministic: "Exact rule",
  heuristic: "Heuristic",
  model: "Judge model",
};

function Judge({
  value,
  providers,
  onChange,
}: {
  value: Settings["judge"];
  providers: ProviderOut[];
  onChange: (judge: Settings["judge"]) => void;
}) {
  return (
    <div className="grid gap-4 sm:grid-cols-3">
      <Field
        label="Judge"
        hint={
          providers.length === 0 ? (
            <>
              Add an OpenAI or Anthropic key under{" "}
              <Link href="/integrations" className="underline">
                Integrations
              </Link>
              .
            </>
          ) : (
            "A model that grades answers. Its tokens are counted separately."
          )
        }
      >
        <Select
          value={value?.provider_config_id ?? ""}
          onChange={(event) =>
            onChange(event.target.value ? { ...value, provider_config_id: event.target.value } : null)
          }
        >
          <option value="">No judge, rules only</option>
          {providers.map((item) => (
            <option key={item.id} value={item.id}>
              {item.name}
            </option>
          ))}
        </Select>
      </Field>
      {value && (
        <>
          <Field label="Judge model" optional>
            <Input
              value={value.model ?? ""}
              placeholder={
                providers.find((item) => item.id === value.provider_config_id)?.default_model ?? ""
              }
              onChange={(event) => onChange({ ...value, model: event.target.value || null })}
            />
          </Field>
          <Field label="Judge effort">
            <Select
              value={value.effort ?? ""}
              onChange={(event) =>
                onChange({ ...value, effort: (event.target.value || null) as "low" | null })
              }
            >
              <option value="">Model default</option>
              {EFFORTS.map((effort) => (
                <option key={effort} value={effort}>
                  {humanize(effort)}
                </option>
              ))}
            </Select>
          </Field>
        </>
      )}
    </div>
  );
}

function Policy({ value, onChange }: { value: string | null; onChange: (id: string | null) => void }) {
  const policies = useApi<PolicyOut[]>("/security/policies");
  return (
    <Field label="Security policy" hint="The rules that the policy violation metric checks.">
      <Select value={value ?? ""} onChange={(event) => onChange(event.target.value || null)}>
        <option value="">Choose a policy</option>
        {policies.data?.map((policy) => (
          <option key={policy.id} value={policy.id}>
            {policy.name}
          </option>
        ))}
      </Select>
    </Field>
  );
}

function Gates({
  gates,
  selected,
  metrics,
  onChange,
}: {
  gates: Settings["gates"];
  selected: string[];
  metrics: MetricInfo[];
  onChange: (gates: Settings["gates"]) => void;
}) {
  const aggregates = useApi<Record<string, string>>("/gate-metrics");
  const patch = (index: number, change: Partial<Settings["gates"][number]>) =>
    onChange(gates.map((gate, position) => (position === index ? { ...gate, ...change } : gate)));
  return (
    <div className="space-y-3">
      {gates.length > 0 && (
        <Table>
          <thead>
            <tr>
              <th scope="col">Measure</th>
              <th scope="col">Must be</th>
              <th scope="col">Value</th>
              <th scope="col">Blocks the release</th>
              <th scope="col" aria-label="Remove" />
            </tr>
          </thead>
          <tbody>
            {gates.map((gate, index) => (
              <tr key={index}>
                <td className="min-w-52">
                  <Select
                    aria-label="Measure"
                    value={gate.metric}
                    onChange={(event) => patch(index, { metric: event.target.value })}
                  >
                    <optgroup label="Whole run">
                      {Object.entries(aggregates.data ?? {}).map(([key, name]) => (
                        <option key={key} value={key}>
                          {name}
                        </option>
                      ))}
                    </optgroup>
                    <optgroup label="Average of a selected metric">
                      {metrics
                        .filter((item) => selected.includes(item.key))
                        .map((item) => (
                          <option key={item.key} value={item.key}>
                            {item.name}
                          </option>
                        ))}
                    </optgroup>
                  </Select>
                </td>
                <td className="min-w-32">
                  <Select
                    aria-label="Must be"
                    value={gate.operator}
                    onChange={(event) => patch(index, { operator: event.target.value as ">=" })}
                  >
                    <option value=">=">At least</option>
                    <option value="<=">At most</option>
                    <option value="==">Exactly</option>
                  </Select>
                </td>
                <td className="min-w-28">
                  <Input
                    aria-label="Value"
                    type="number"
                    step="any"
                    min={0}
                    max={RATIO_METRICS.has(gate.metric) || selected.includes(gate.metric) ? 1 : undefined}
                    value={Number.isFinite(gate.value) ? gate.value : ""}
                    onChange={(event) => patch(index, { value: event.target.valueAsNumber })}
                  />
                </td>
                <td>
                  <Checkbox
                    aria-label="Blocks the release"
                    checked={gate.blocking ?? true}
                    onCheckedChange={(checked) => patch(index, { blocking: checked === true })}
                  />
                </td>
                <td className="text-right">
                  <Button
                    variant="ghost"
                    size="icon"
                    aria-label="Remove gate"
                    onClick={() => onChange(gates.filter((_, position) => position !== index))}
                  >
                    <Trash2 />
                  </Button>
                </td>
              </tr>
            ))}
          </tbody>
        </Table>
      )}
      <Button
        size="sm"
        onClick={() => onChange([...gates, { metric: "score", operator: ">=", value: 0.8, blocking: true }])}
      >
        <Plus /> Add a gate
      </Button>
    </div>
  );
}

export function ProfileSummary({ draft, cases }: { draft: Draft; cases: number | undefined }) {
  return (
    <p className="text-[13px] text-ink-2">
      {cases !== undefined ? plural(cases, "case") : "No dataset"},{" "}
      {plural(draft.settings.metrics.length, "metric")}, {plural(draft.settings.gates.length, "gate")}, up to{" "}
      {formatNumber(draft.settings.execution.concurrency)} at once
      {draft.settings.judge && (
        <>
          {" "}
          <Badge tone="info">Judge model</Badge>
        </>
      )}
    </p>
  );
}
