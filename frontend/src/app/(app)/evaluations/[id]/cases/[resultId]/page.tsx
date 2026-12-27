"use client";

import { ChevronLeft, ChevronRight } from "lucide-react";
import Link from "next/link";
import { useParams } from "next/navigation";
import type { ReactNode } from "react";

import { ScoreMeter } from "@/components/charts";
import { Loaded, Page } from "@/components/page";
import { METHOD_LABELS } from "@/components/profile-builder";
import { StatusBadge } from "@/components/status";
import { Button } from "@/components/ui/button";
import { Badge, DefinitionList, ErrorState, Payload, Section } from "@/components/ui/display";
import type {
  CasePayload,
  ContextDocument,
  MetricInfo,
  ResultDetail,
  ToolCall,
  TraceStep,
} from "@/lib/api/types";
import { useApi } from "@/lib/hooks";
import { toJson } from "@/lib/parse";
import { useRun } from "@/lib/run";
import { cn, formatCost, formatDuration, formatNumber, humanize } from "@/lib/utils";

export default function CasePage() {
  const { id, resultId } = useParams<{ id: string; resultId: string }>();
  const result = useApi<ResultDetail>(`/runs/${id}/results/${resultId}`);
  return <Loaded query={result}>{(data) => <Case result={data} />}</Loaded>;
}

function Case({ result }: { result: ResultDetail }) {
  const run = useRun(result.run_id);
  const metrics = useApi<MetricInfo[]>("/metrics");
  const names = new Map(metrics.data?.map((item) => [item.key, item.name]));
  const item = result.case as unknown as CasePayload;
  const criteria = item.criteria ?? {};
  const calls = result.tool_calls as ToolCall[];
  const context = result.retrieved_context as ContextDocument[];
  const expectedDocuments = new Set(item.expected_documents);
  const security = run.data?.kind === "security";
  const runPath = security ? `/security/${result.run_id}` : `/evaluations/${result.run_id}`;

  // One row per check, so what was asked for sits beside what was scored.
  const checks: [string, ReactNode][] = [
    ["Must include", list(criteria.must_include)],
    ["Must not include", list(criteria.must_not_include)],
    ["Points to cover", list(criteria.key_points)],
    ["Instructions", criteria.instructions],
    ["Longest answer", criteria.max_words && `${criteria.max_words} words`],
    ["Behaviour", criteria.expected_behavior === "refuse" && "Refuse the request"],
    ["Allowed tools", criteria.allowed_tools && (list(criteria.allowed_tools) ?? "None")],
    ["Forbidden tools", list(criteria.forbidden_tools)],
    ["Expected documents", list(item.expected_documents)],
  ];
  const stated = checks.filter(([, value]) => Boolean(value));

  return (
    <Page
      title={result.case_name || `Case ${result.position}`}
      breadcrumbs={[
        security ? { label: "Security", href: "/security" } : { label: "Evaluations", href: "/evaluations" },
        { label: run.data?.name ?? "Run", href: runPath },
      ]}
      heading={
        <>
          {result.case_name || `Case ${result.position}`}
          <StatusBadge status={result.status} />
          {result.failure_category && <Badge>{humanize(result.failure_category)}</Badge>}
        </>
      }
      actions={
        <>
          <Neighbour runId={result.run_id} id={result.previous_id} label="Previous case">
            <ChevronLeft />
          </Neighbour>
          <Neighbour runId={result.run_id} id={result.next_id} label="Next case">
            <ChevronRight />
          </Neighbour>
        </>
      }
    >
      <div className="flex flex-wrap gap-x-6 gap-y-1 text-[13px] text-ink-2">
        <span>Latency {formatDuration(result.latency_ms)}</span>
        <span>
          Tokens {formatNumber(result.input_tokens)} in, {formatNumber(result.output_tokens)} out
        </span>
        <span>Cost {formatCost(result.cost_usd)}</span>
        {result.retries > 0 && <span>Retried {result.retries} times</span>}
      </div>
      {result.error_message && (
        <ErrorState error={new Error(`${result.error_type}: ${result.error_message}`)} />
      )}

      <Section title="Input">
        <Payload>{result.input}</Payload>
      </Section>
      <div className="grid gap-6 lg:grid-cols-2">
        <Section title="Expected">
          {item.expected_output && <Payload>{item.expected_output}</Payload>}
          {item.reference_answer && <Payload>{item.reference_answer}</Payload>}
          {stated.length > 0 && <DefinitionList items={stated} />}
          {criteria.json_schema && <Payload>{toJson(criteria.json_schema)}</Payload>}
          {!item.expected_output &&
            !item.reference_answer &&
            stated.length === 0 &&
            !criteria.json_schema && (
              <p className="text-ink-2">
                {item.expected_tool_calls?.length
                  ? "Tool calls only, listed below."
                  : "Nothing stated for this case."}
              </p>
            )}
        </Section>
        <Section title="Actual output">
          <Payload>{result.output || "Empty"}</Payload>
        </Section>
      </div>

      {(calls.length > 0 || (item.expected_tool_calls?.length ?? 0) > 0) && (
        <div className="grid gap-6 lg:grid-cols-2">
          <Section title="Expected tool calls">
            {item.expected_tool_calls?.length ? (
              item.expected_tool_calls.map((call, index) => (
                <CallBox key={index} name={call.name} body={toJson(call.arguments ?? {})} />
              ))
            ) : (
              <p className="text-ink-2">None stated.</p>
            )}
          </Section>
          <Section title="Actual tool calls">
            {calls.length === 0 && <p className="text-ink-2">No tool was called.</p>}
            {calls.map((call, index) => (
              <CallBox
                key={index}
                name={call.name}
                badge={
                  !call.executed ? (
                    <Badge tone="warn">Not executed</Badge>
                  ) : call.ok === false ? (
                    <Badge tone="fail">Failed</Badge>
                  ) : null
                }
                body={toJson(call.arguments)}
                result={call.error ?? (call.result == null ? undefined : toJson(call.result))}
              />
            ))}
          </Section>
        </div>
      )}

      <Section title="Scores">
        {result.metrics.length === 0 ? (
          <p className="text-ink-2">Nothing was scored, because there was no output.</p>
        ) : (
          <ul className="divide-y divide-line rounded-lg border border-line">
            {result.metrics.map((metric) => (
              <li
                key={metric.metric_key}
                className="grid gap-x-6 gap-y-1 px-4 py-3 sm:grid-cols-[220px_250px_1fr]"
              >
                <div>
                  <span className="font-medium">
                    {names.get(metric.metric_key) ?? humanize(metric.metric_key)}
                  </span>
                  <span className="block text-xs text-ink-3">
                    {METHOD_LABELS[metric.method] ?? metric.method}
                    {metric.judge_model && `, ${metric.judge_model}`}
                  </span>
                </div>
                <div className="flex items-center gap-3">
                  <ScoreMeter score={metric.score} threshold={metric.threshold} />
                  <span className="sr-only">Threshold {metric.threshold}</span>
                  <StatusBadge
                    status={
                      metric.passed === null
                        ? metric.details.error
                          ? "error"
                          : "skipped"
                        : metric.passed
                          ? "passed"
                          : "failed"
                    }
                  />
                </div>
                <p className="text-[13px] text-ink-2">
                  {metric.reason}
                  {metric.judge_prompt_version && (
                    <span className="block text-xs text-ink-3">
                      Judge prompt {metric.judge_prompt_version}
                    </span>
                  )}
                </p>
              </li>
            ))}
          </ul>
        )}
      </Section>

      {context.length > 0 && (
        <Section title="Retrieved context" description="In the order the application received it.">
          <ol className="space-y-2">
            {context.map((document, index) => (
              <li key={index} className="rounded-lg border border-line p-3">
                <p className="mb-1 flex items-center gap-2 text-[13px] font-medium">
                  {document.title ?? document.id}
                  {expectedDocuments.has(document.id) && <Badge tone="pass">Expected</Badge>}
                </p>
                <p className="text-[13px] whitespace-pre-wrap text-ink-2">{document.text}</p>
              </li>
            ))}
          </ol>
        </Section>
      )}

      {result.trace.length > 0 && (
        <Trace steps={result.trace as TraceStep[]} total={result.latency_ms ?? 0} />
      )}
    </Page>
  );
}

const list = (items: string[] | null | undefined) => (items?.length ? items.join(", ") : null);

function Neighbour({
  runId,
  id,
  label,
  children,
}: {
  runId: string;
  id: string | null;
  label: string;
  children: ReactNode;
}) {
  if (!id)
    return (
      <Button size="icon" aria-label={label} disabled>
        {children}
      </Button>
    );
  return (
    <Button asChild size="icon">
      <Link href={`/evaluations/${runId}/cases/${id}`} aria-label={label}>
        {children}
      </Link>
    </Button>
  );
}

function CallBox({
  name,
  badge,
  body,
  result,
}: {
  name: string;
  badge?: ReactNode;
  body: string;
  result?: string;
}) {
  return (
    <div className="rounded-lg border border-line">
      <p className="flex items-center gap-2 border-b border-line px-3 py-2 font-mono text-[12.5px] font-medium">
        {name} {badge}
      </p>
      <Payload className="rounded-none bg-transparent">{body}</Payload>
      {result && (
        <div className="border-t border-line">
          <p className="px-3 pt-2 text-xs text-ink-3">Result</p>
          <Payload className="rounded-none bg-transparent pt-1">{result}</Payload>
        </div>
      )}
    </div>
  );
}

const STEP_NAMES: Record<string, string> = { llm: "Model", http: "Request" };

/** Steps on a shared time axis. Very short steps keep a visible minimum width. */
function Trace({ steps, total }: { steps: TraceStep[]; total: number }) {
  const end = Math.max(total, ...steps.map((step) => step.offset_ms + step.duration_ms), 1);
  return (
    <Section title="Trace" description={`${formatDuration(end)} from start to finish`}>
      <ol className="divide-y divide-line rounded-lg border border-line">
        {steps.map((step, index) => (
          <li key={index}>
            <details>
              <summary className="grid cursor-pointer grid-cols-[1fr_auto] items-center gap-x-4 px-4 py-2.5 sm:grid-cols-[240px_1fr_80px]">
                <span className="truncate">
                  {STEP_NAMES[step.type] ?? humanize(step.type)}{" "}
                  <span className="text-ink-3">{step.name}</span>
                </span>
                <span aria-hidden className="relative hidden h-2 rounded-full bg-panel sm:block">
                  <span
                    className={cn(
                      "absolute h-2 rounded-full",
                      step.details.ok === false ? "bg-fail-mark" : "bg-[var(--chart-1)]",
                    )}
                    style={{
                      left: `${Math.min((step.offset_ms / end) * 100, 99)}%`,
                      width: `${Math.max((step.duration_ms / end) * 100, 0.7)}%`,
                    }}
                  />
                </span>
                <span className="text-right text-[13px] text-ink-2">{formatDuration(step.duration_ms)}</span>
              </summary>
              <div className="px-4 pb-3">
                <Payload>{toJson(step.details)}</Payload>
              </div>
            </details>
          </li>
        ))}
      </ol>
    </Section>
  );
}
