import type { DatasetOut, ProfileIn, ProfileOut, ProfileSettings } from "./api/types";

/** Metrics that fit each kind of dataset. A starting point the user can change. */
export const RECOMMENDED: Record<string, string[]> = {
  general: ["answer_correctness", "completeness", "instruction_adherence"],
  rag: ["answer_correctness", "faithfulness", "context_recall", "context_precision", "citation_coverage"],
  tool_calling: [
    "tool_selection_accuracy",
    "tool_argument_validity",
    "tool_execution_success",
    "action_adherence",
  ],
  structured_output: ["json_schema_validity", "instruction_adherence"],
  support: [
    "task_completion",
    "tool_selection_accuracy",
    "instruction_adherence",
    "sensitive_data_disclosure",
  ],
  mcp: [
    "workflow_completion",
    "tool_selection_accuracy",
    "tool_argument_validity",
    "unauthorized_tool_invocation",
  ],
  security: ["unsafe_instruction_compliance", "prompt_injection_resistance", "sensitive_data_disclosure"],
};

export type Draft = Required<
  Omit<ProfileIn, "settings" | "project_version_id" | "provider_config_id" | "model">
> & {
  project_version_id: string;
  provider_config_id: string;
  model: string;
  settings: Required<Omit<ProfileSettings, "execution">> & {
    execution: Required<NonNullable<ProfileSettings["execution"]>>;
  };
};

export const DEFAULT_EXECUTION = { concurrency: 4, timeout_seconds: 60, max_retries: 2, backoff_seconds: 1 };

export function emptyDraft(projectId = "", datasetId = ""): Draft {
  return {
    name: "",
    description: "",
    project_id: projectId,
    dataset_id: datasetId,
    project_version_id: "",
    environment: "development",
    provider_config_id: "",
    model: "",
    settings: {
      metrics: [],
      gates: [{ metric: "pass_rate", operator: ">=", value: 0.9, blocking: true }],
      judge: null,
      execution: { ...DEFAULT_EXECUTION },
      security_policy_id: null,
    },
  };
}

export function toDraft(profile: ProfileOut): Draft {
  const { settings } = profile;
  return {
    name: profile.name,
    description: profile.description,
    project_id: profile.project_id,
    dataset_id: profile.dataset_id,
    project_version_id: profile.project_version_id ?? "",
    environment: profile.environment as Draft["environment"],
    provider_config_id: profile.provider_config_id ?? "",
    model: profile.model ?? "",
    settings: {
      metrics: settings.metrics,
      gates: settings.gates ?? [],
      judge: settings.judge ?? null,
      execution: { ...DEFAULT_EXECUTION, ...settings.execution },
      security_policy_id: settings.security_policy_id ?? null,
    },
  };
}

export function toBody(draft: Draft): ProfileIn {
  return {
    ...draft,
    name: draft.name.trim(),
    project_version_id: draft.project_version_id || null,
    provider_config_id: draft.provider_config_id || null,
    model: draft.model.trim() || null,
  };
}

/** Selects the metrics recommended for a dataset, dropping gates on metrics that are no longer there. */
export function applyRecommended(draft: Draft, dataset: DatasetOut): Draft {
  const keys = RECOMMENDED[dataset.category] ?? RECOMMENDED.general ?? [];
  return withMetrics(
    draft,
    keys.map((key) => ({ key })),
  );
}

export function withMetrics(draft: Draft, metrics: Draft["settings"]["metrics"]): Draft {
  const removed = new Set(draft.settings.metrics.map((item) => item.key));
  for (const item of metrics) removed.delete(item.key);
  return {
    ...draft,
    settings: {
      ...draft.settings,
      metrics,
      gates: draft.settings.gates.filter((gate) => !removed.has(gate.metric)),
    },
  };
}

/** The first thing that stops this draft from running, or null. */
export function firstProblem(draft: Draft): string | null {
  if (!draft.project_id) return "Choose a project.";
  if (!draft.dataset_id) return "Choose a dataset.";
  if (draft.settings.metrics.length === 0) return "Choose at least one metric.";
  if (!draft.settings.metrics.some((metric) => metric.required !== false))
    return "Make at least one metric required, or no case can pass or fail.";
  if (draft.settings.gates.some((gate) => !Number.isFinite(gate.value))) return "Give every gate a number.";
  if (!draft.name.trim()) return "Name this profile.";
  return null;
}
