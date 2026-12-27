"use client";

import { type ReactNode, useSyncExternalStore } from "react";

import { Page } from "@/components/page";
import { METHOD_LABELS } from "@/components/profile-builder";
import { Button } from "@/components/ui/button";
import { CodeBlock, Table, TextLink } from "@/components/ui/display";
import type { MetricInfo } from "@/lib/api/types";
import { useApi } from "@/lib/hooks";
import { MCP_HUB, REPOSITORY } from "@/lib/links";
import { useSession } from "@/lib/session";
import { caseExample, curlRun, endpointExample, webhookExample, workflow } from "@/lib/snippets";

const TOPICS = [
  ["start", "First evaluation"],
  ["cases", "Test cases"],
  ["metrics", "Metrics"],
  ["endpoint", "Testing your own application"],
  ["pipeline", "GitHub Actions"],
  ["api", "API"],
  ["webhooks", "Webhooks"],
  ["mcp", "MCP servers"],
] as const;

const subscribe = () => () => undefined;

export default function DocsPage() {
  const origin = useSyncExternalStore(
    subscribe,
    () => window.location.origin,
    () => "https://agenteval.example.com",
  );
  return (
    <Page
      title="Documentation"
      description="How to use AgentEval, and how to call it from your own code."
      actions={
        <>
          <Button asChild>
            <a href="/api/docs">API reference</a>
          </Button>
          <Button asChild>
            <a href={`${REPOSITORY}/tree/main/docs`}>More guides on GitHub</a>
          </Button>
        </>
      }
    >
      <div className="grid gap-10 lg:grid-cols-[180px_minmax(0,1fr)]">
        <nav aria-label="On this page" className="hidden lg:block">
          <ul className="sticky top-6 space-y-1.5 text-[13px]">
            {TOPICS.map(([id, name]) => (
              <li key={id}>
                <a href={`#${id}`} className="text-ink-2 hover:text-ink">
                  {name}
                </a>
              </li>
            ))}
          </ul>
        </nav>
        <div className="min-w-0 max-w-3xl space-y-12">
          <Topic id="start">
            <ol className="list-decimal space-y-1.5 pl-5">
              <li>Create a project for the application you want to test.</li>
              <li>Add a dataset. Start from an example, type cases, or import JSON or JSONL.</li>
              <li>Choose “New evaluation”, pick the dataset and metrics, and set release gates.</li>
              <li>Run it. Results appear while the cases finish. Open a failed case to see why it failed.</li>
              <li>Set a good run as the baseline. From then on, every new run is checked for regressions.</li>
            </ol>
            <p>
              Without a provider, runs use the built-in reference agent. It follows keyword rules and is not a
              language model, so its results say nothing about any real model.
            </p>
          </Topic>
          <Topic id="cases">
            <p>
              Only <code>input</code> is required. Add what a good answer looks like, and each metric uses the
              parts it needs. A metric that lacks its data reports “not scored” instead of guessing.
            </p>
            <CodeBlock title="One test case" code={caseExample} />
          </Topic>
          <Topic id="metrics">
            <p>
              Exact rules always give the same score. Heuristics compare words and can misjudge a correct
              answer in other words. Judge models are the most flexible, cost tokens and can vary between
              runs. Every result shows which one was used.
            </p>
            <Metrics />
          </Topic>
          <Topic id="endpoint">
            <p>
              Connect your application under Integrations as “Your HTTP endpoint”. AgentEval sends one request
              per case. Only <code>output</code> is required in the answer; the other fields let AgentEval
              score retrieval, tool use and cost.
            </p>
            <CodeBlock title="Request and response" code={endpointExample} />
          </Topic>
          <Topic id="pipeline">
            <p>
              Create an API key with the read and evaluate permissions, and save it as the repository secret{" "}
              <code>AGENTEVAL_API_KEY</code>. The job starts the profile, waits, writes a summary, and fails
              when a blocking gate fails or the run regressed against the baseline. GitHub must be able to
              reach this AgentEval.
            </p>
            <CodeBlock title=".github/workflows/agenteval.yml" code={workflow(origin)} />
          </Topic>
          <Topic id="api">
            <p>
              Everything in this app is available at <code>/api/v1</code>. Send an API key as a bearer token.
              Lists take <code>limit</code> and <code>offset</code>. Errors have a stable{" "}
              <code>error.code</code>, a message and a request id. See the{" "}
              <a href="/api/docs" className="text-accent hover:underline">
                API reference
              </a>{" "}
              for every endpoint.
            </p>
            <CodeBlock title="Run a profile" code={curlRun(origin)} />
          </Topic>
          <Topic id="webhooks">
            <p>
              Each request carries <code>X-AgentEval-Event</code>, a delivery id that stays the same when it
              is retried, a timestamp and a signature. Check the signature before you trust the content.
            </p>
            <CodeBlock title="Check a signature in Python" code={webhookExample} />
          </Topic>
          <Topic id="mcp">
            <p>
              Connect a server that speaks MCP over streamable HTTP, and AgentEval reads its tool list. Copy
              tools into a project version to test how your agent chooses and calls them. In evaluations those
              tools return simulated results, so nothing on the server changes.
            </p>
            <p>
              Any compliant server works. <TextLink href={MCP_HUB}>MCP Integration Hub</TextLink> is one
              example; AgentEval does not depend on it.
            </p>
          </Topic>
        </div>
      </div>
    </Page>
  );
}

function Topic({ id, children }: { id: (typeof TOPICS)[number][0]; children: ReactNode }) {
  return (
    <section id={id} className="scroll-mt-6 space-y-3 leading-relaxed">
      <h2 className="text-lg font-semibold">{TOPICS.find(([key]) => key === id)?.[1]}</h2>
      {children}
    </section>
  );
}

function Metrics() {
  const { status } = useSession();
  const metrics = useApi<MetricInfo[]>(status === "signed-in" ? "/metrics" : null);
  if (!metrics.data)
    return (
      <p>
        <a href={`${REPOSITORY}/blob/main/docs/metrics.md`} className="text-accent hover:underline">
          Definitions of all metrics
        </a>
      </p>
    );
  return (
    <Table>
      <thead>
        <tr>
          <th scope="col">Metric</th>
          <th scope="col">Needs</th>
          <th scope="col">Scored by</th>
        </tr>
      </thead>
      <tbody>
        {metrics.data
          .filter((metric) => metric.scope === "case")
          .map((metric) => (
            <tr key={metric.key} className="align-top">
              <td>
                <span className="font-medium">{metric.name}</span>
                <span className="block text-ink-2">{metric.description}</span>
              </td>
              <td className="text-ink-2">{metric.requirements}</td>
              <td className="text-ink-2">
                {metric.methods.map((method) => METHOD_LABELS[method]).join(" or ")}
              </td>
            </tr>
          ))}
      </tbody>
    </Table>
  );
}
