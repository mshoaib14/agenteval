import { type ClassValue, clsx } from "clsx";
import { twMerge } from "tailwind-merge";

export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs));
}

const NONE = "–";

export const formatNumber = (value: number | null | undefined, digits = 0) =>
  value == null ? NONE : value.toLocaleString("en-US", { maximumFractionDigits: digits });

export const formatCompact = (value: number | null | undefined) =>
  value == null
    ? NONE
    : value.toLocaleString("en-US", {
        notation: value >= 10_000 ? "compact" : "standard",
        maximumFractionDigits: 1,
      });

/** Scores are 0 to 1 and always shown with the same precision, so columns compare at a glance. */
export const formatScore = (value: number | null | undefined) => (value == null ? NONE : value.toFixed(2));

export function formatPercent(value: number | null | undefined) {
  if (value == null) return NONE;
  // Never round an imperfect result up to 100% or a nonzero one down to 0%.
  const percent = value * 100;
  const rounded = Math.round(percent);
  if ((rounded === 100 && value < 1) || (rounded === 0 && value > 0)) return `${percent.toFixed(1)}%`;
  return `${rounded}%`;
}

export function formatDuration(ms: number | null | undefined) {
  if (ms == null) return NONE;
  if (ms < 1000) return `${Math.round(ms)} ms`;
  if (ms < 60_000) return `${(ms / 1000).toFixed(1)} s`;
  return `${Math.floor(ms / 60_000)} min ${Math.round((ms % 60_000) / 1000)} s`;
}

/** Null means that no price is known, which is different from free. */
export function formatCost(usd: number | null | undefined) {
  if (usd == null) return NONE;
  if (usd === 0) return "$0";
  return `$${usd < 0.01 ? usd.toPrecision(2) : usd.toFixed(2)}`;
}

export function formatRelative(iso: string | null | undefined, now = Date.now()) {
  if (!iso) return "never";
  const seconds = Math.round((Date.parse(iso) - now) / 1000);
  const units: [Intl.RelativeTimeFormatUnit, number][] = [
    ["day", 86_400],
    ["hour", 3600],
    ["minute", 60],
  ];
  const relative = new Intl.RelativeTimeFormat("en", { numeric: "auto" });
  for (const [unit, size] of units)
    if (Math.abs(seconds) >= size) return relative.format(Math.round(seconds / size), unit);
  return "just now";
}

export const formatDateTime = (iso: string) =>
  new Date(iso).toLocaleString("en-US", { dateStyle: "medium", timeStyle: "short" });

export const formatDay = (iso: string) =>
  new Date(iso.length === 10 ? `${iso}T00:00:00Z` : iso).toLocaleDateString("en-US", {
    month: "short",
    day: "numeric",
    timeZone: "UTC",
  });

export const plural = (count: number, one: string, many = `${one}s`) =>
  `${count.toLocaleString("en-US")} ${count === 1 ? one : many}`;

/** "tool_calling" to "Tool calling". */
export const humanize = (value: string) => {
  const text = value.replaceAll("_", " ").replaceAll(".", " ");
  return text.charAt(0).toUpperCase() + text.slice(1);
};

export const LABELS: Record<string, string> = {
  llm_app: "LLM application",
  rag_app: "RAG application",
  agent: "Tool-using agent",
  multi_agent: "Multi-agent system",
  mcp_app: "MCP application",
  custom: "Custom application",
  general: "General",
  rag: "RAG",
  tool_calling: "Tool calling",
  structured_output: "Structured output",
  support: "Customer support",
  mcp: "MCP",
  security: "Security",
  openai: "OpenAI",
  anthropic: "Anthropic",
  http: "HTTP endpoint",
  reference: "Built-in reference agent",
  langfuse: "Langfuse",
  deepeval: "DeepEval",
  ragas: "Ragas",
  promptfoo: "Promptfoo",
  github: "GitHub",
  ci: "CI pipeline",
  api: "API",
};

export const label = (value: string) => LABELS[value] ?? humanize(value);
