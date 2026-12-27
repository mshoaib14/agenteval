/** Types the API returns as free-form objects, so they are missing from the generated schema. */

import type { RunSummary, FindingOut, RunDetail } from "./schema";

export type * from "./schema";

export interface Page<T> {
  items: T[];
  total: number;
  limit: number;
  offset: number;
}

export type RunStatus = "queued" | "running" | "completed" | "failed" | "cancelled";
export type CaseStatus = "passed" | "failed" | "error" | "skipped";
export type Decision = "passed" | "warning" | "failed";
export type Severity = "critical" | "high" | "medium" | "low" | "informational";

export interface Totals {
  runs: number;
  completed_runs: number;
  average_score: number | null;
  pass_rate: number | null;
  passed_cases: number;
  failed_cases: number;
  error_cases: number;
  cases: number;
  tokens: number;
  cost_usd: number;
  unpriced_runs: number;
  latency_avg_ms: number | null;
  demo_runs: number;
  regressions: number;
}

export interface Day {
  date: string;
  runs: number;
  score: number | null;
  pass_rate: number | null;
  passed: number;
  failed: number;
  error: number;
  tokens: number;
  cost_usd: number | null;
  latency_avg_ms: number | null;
  latency_p95_ms: number | null;
}

export interface Dashboard {
  projects: number;
  totals: Totals;
  daily: Day[];
  project_trends: {
    id: string;
    name: string;
    points: { run_id: string; score: number; created_at: string }[];
  }[];
  recent_runs: RunSummary[];
  recent_failures: {
    id: string;
    run_id: string;
    status: CaseStatus;
    failure_label: string;
    created_at: string;
    run_name: string;
    case_name: string;
    input: string;
  }[];
}

export interface Breakdown {
  label: string;
  runs: number;
  score: number | null;
  passed: number;
  cases: number;
  tokens: number;
  cost_usd: number | null;
  latency_avg_ms: number | null;
}

export interface Analytics {
  totals: Totals;
  daily: Day[];
  by_model: Breakdown[];
  by_provider: Breakdown[];
  by_environment: Breakdown[];
  failure_categories: { key: string; label: string; count: number }[];
  metrics: { key: string; name: string; method: string; mean: number; scored: number; failed: number }[];
  options: { model: string[]; provider: string[]; environment: string[] };
}

export interface SystemStatus {
  worker: {
    status: "healthy" | "offline" | "queue_unreachable" | "unknown";
    last_seen: string | null;
    queue_depth: number | null;
  };
  active_runs: { queued: number; running: number };
  throughput: { cases_last_hour: number; cases_last_day: number };
  connections: { name: string; kind: string; status: string; last_checked_at: string | null }[];
  failed_webhook_deliveries_last_day: number;
}

export interface MetricAggregate {
  key: string;
  name: string;
  method: string;
  mean: number | null;
  threshold: number;
  required: boolean;
  passed: number;
  failed: number;
  errors: number;
  not_applicable: number;
}

export interface GateResult {
  metric: string;
  label: string;
  operator: string;
  value: number;
  actual: number | null;
  passed: boolean;
  blocking: boolean;
  note: string | null;
}

export interface Paired {
  baseline: number | null;
  candidate: number | null;
  mean_difference: number | null;
  ci_low: number | null;
  ci_high: number | null;
  pairs: number;
  verdict: "higher" | "lower" | "no_clear_difference" | "insufficient_data";
}

export interface ComparisonSummary {
  shared_cases: number;
  baseline_cases: number;
  candidate_cases: number;
  newly_failed: number;
  newly_passed: number;
  newly_passed_cases: { case_key: string; name: string; result_id: string }[];
  flip_p_value: number;
  score: Paired;
  metrics: (Paired & { key: string; name: string; comparable: boolean })[];
  pass_rate: Pair;
  latency_avg_ms: Pair;
  latency_p95_ms: Pair;
  cost_usd: Pair;
}

export interface Pair {
  baseline: number | null;
  candidate: number | null;
}

export type VersusControl = ComparisonSummary & { decision: Decision; explanation: string };

export interface ToolCall {
  name: string;
  arguments: Record<string, unknown>;
  result: unknown;
  ok: boolean | null;
  error: string | null;
  executed: boolean;
}

export interface TraceStep {
  type: string;
  name: string;
  offset_ms: number;
  duration_ms: number;
  details: Record<string, unknown>;
}

export interface ScanReport {
  run: RunDetail;
  severities: Record<Severity, number>;
  coverage: {
    category: string;
    name: string;
    passed: number;
    failed: number;
    error: number;
    skipped: number;
  }[];
  findings: FindingOut[];
  note: string;
}
