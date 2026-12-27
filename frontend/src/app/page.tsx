import Image, { type StaticImageData } from "next/image";
import Link from "next/link";
import type { ReactNode } from "react";

import { Logo } from "@/components/logo";
import { MarketingHeader } from "@/components/marketing/header";
import { CaseStrip, StatusBadge } from "@/components/status";
import { Button } from "@/components/ui/button";
import { CodeBlock } from "@/components/ui/display";
import caseView from "@/images/case.png";
import regressionView from "@/images/regression.png";
import scanView from "@/images/scan.png";
import { CATALOG } from "@/lib/integrations";
import { REPOSITORY } from "@/lib/links";
import { workflow } from "@/lib/snippets";

const WORKFLOW = [
  [
    "Collect cases",
    "Write them, import JSON, JSONL or Promptfoo files, or start from an example. Every run uses a frozen copy.",
  ],
  [
    "Run a version",
    "Test a prompt on OpenAI or Anthropic models, or let AgentEval call your own HTTP endpoint.",
  ],
  [
    "See what failed",
    "Open any case to compare the expected and actual answer, tool calls, context and trace.",
  ],
  ["Hold the line", "Mark a good run as the baseline. Later runs that fall behind it fail their pipeline."],
] as const;

const CAPABILITIES = [
  ["Answers", "Correctness, relevance, completeness, instructions and JSON schema."],
  ["Retrieval", "Context precision and recall, hit rate, faithfulness and citations."],
  ["Agents", "Tool choice, arguments, order of steps, and actions that were not allowed."],
  ["Operations", "Latency, tokens, estimated cost, errors, retries and timeouts."],
  [
    "Security",
    "Built-in probes for prompt injection, leaks and unauthorized tool use, plus your own policies.",
  ],
  ["Experiments", "Up to six variants on the same cases, with paired intervals instead of a lucky winner."],
] as const;

export default function LandingPage() {
  return (
    <>
      <MarketingHeader />
      <main>
        <div className="mx-auto max-w-[1200px] px-5 pt-14 pb-16 sm:px-8 sm:pt-20">
          <h1 className="max-w-[17ch] text-[clamp(2.5rem,6.2vw,4.5rem)] leading-[1.02] font-semibold tracking-[-0.035em]">
            Know what broke before you release
          </h1>
          <p className="mt-6 max-w-[58ch] text-lg leading-relaxed text-ink-2">
            AgentEval runs your LLM application, RAG system or agent against your own test cases, compares the
            result with your last good version, and stops the release when it got worse.
          </p>
          <div className="mt-8 flex flex-wrap gap-3">
            <Button asChild variant="primary" size="lg">
              <Link href="/register">Create account</Link>
            </Button>
            <Button asChild size="lg">
              <Link href="/docs">Read the documentation</Link>
            </Button>
          </div>
          <Verdict />
        </div>

        <section className="border-y border-line bg-panel">
          <div className="mx-auto max-w-[1200px] px-5 py-16 sm:px-8">
            <h2 className="max-w-[24ch] text-3xl font-semibold tracking-tight">
              Every verdict leads back to a case
            </h2>
            <p className="mt-3 max-w-[62ch] text-ink-2">
              A failed gate names the metrics that fell and the cases behind them. Each score says how it was
              made: by an exact rule, a heuristic or a judge model.
            </p>
            <Shot
              src={regressionView}
              alt="A comparison with its verdict, both runs case by case, and the findings"
              priority
            />
          </div>
        </section>

        <section className="mx-auto max-w-[1200px] px-5 py-16 sm:px-8">
          <h2 className="text-3xl font-semibold tracking-tight">From test cases to a release decision</h2>
          <ol className="mt-8 grid gap-x-8 gap-y-8 sm:grid-cols-2 lg:grid-cols-4">
            {WORKFLOW.map(([title, text], index) => (
              <li key={title} className="border-t-2 border-ink pt-4">
                <h3 className="font-semibold">
                  {index + 1}. {title}
                </h3>
                <p className="mt-1.5 text-ink-2">{text}</p>
              </li>
            ))}
          </ol>
        </section>

        <section id="capabilities" className="scroll-mt-8 border-t border-line">
          <div className="mx-auto grid max-w-[1200px] gap-x-16 gap-y-8 px-5 py-16 sm:px-8 lg:grid-cols-[1fr_2fr]">
            <div>
              <h2 className="text-3xl font-semibold tracking-tight">What it measures</h2>
              <p className="mt-3 text-ink-2">
                A metric that lacks the data it needs reports “not scored”. It never fills the gap with a
                guess.
              </p>
            </div>
            <dl className="divide-y divide-line border-y border-line">
              {CAPABILITIES.map(([title, text]) => (
                <div key={title} className="grid gap-x-6 gap-y-1 py-4 sm:grid-cols-[160px_1fr]">
                  <dt className="font-semibold">{title}</dt>
                  <dd className="text-ink-2">{text}</dd>
                </div>
              ))}
            </dl>
          </div>
        </section>

        <section id="pipeline" className="scroll-mt-8 border-y border-line bg-panel">
          <div className="mx-auto grid max-w-[1200px] gap-x-16 gap-y-8 px-5 py-16 sm:px-8 lg:grid-cols-[1fr_1.4fr]">
            <div className="space-y-4">
              <h2 className="text-3xl font-semibold tracking-tight">Quality gates on every pull request</h2>
              <p className="text-ink-2">
                One step starts the evaluation, waits for it, writes a summary to the job, and exits with an
                error when a gate fails or the run regressed.
              </p>
              <p className="text-ink-2">
                Any other pipeline can do the same with two API calls. Reports come as JSON, CSV and JUnit
                XML.
              </p>
              <Link href="/docs#pipeline" className="inline-block text-accent hover:underline">
                Set up the pipeline
              </Link>
            </div>
            <CodeBlock
              title=".github/workflows/agenteval.yml"
              code={workflow("https://agenteval.example.com")}
              className="min-w-0"
            />
          </div>
        </section>

        <section className="mx-auto max-w-[1200px] px-5 py-16 sm:px-8">
          <h2 className="text-3xl font-semibold tracking-tight">Example reports</h2>
          <p className="mt-3 max-w-[62ch] text-ink-2">
            From the sample workspace that comes with AgentEval. The scores are real output of the evaluation
            engine; the agents it tested are simulated.
          </p>
          <div className="grid gap-x-8 lg:grid-cols-2">
            <figure>
              <Shot src={scanView} alt="Security scan report with findings by severity" />
              <figcaption className="mt-3 text-ink-2">
                A security scan, with evidence and a fix for each finding.
              </figcaption>
            </figure>
            <figure>
              <Shot src={caseView} alt="One test case with expected and actual tool calls and its scores" />
              <figcaption className="mt-3 text-ink-2">
                One failed case: the agent searched for the wrong company name.
              </figcaption>
            </figure>
          </div>
        </section>

        <section className="border-t border-line">
          <div className="mx-auto max-w-[1200px] px-5 py-16 sm:px-8">
            <h2 className="text-3xl font-semibold tracking-tight">Works with the tools you have</h2>
            <p className="mt-3 max-w-[62ch] text-ink-2">
              All of them are optional. Credentials are encrypted, and your browser never sees them again.
            </p>
            <dl className="mt-8 grid gap-x-10 gap-y-6 sm:grid-cols-2 lg:grid-cols-3">
              {CATALOG.map((entry) => (
                <div key={entry.kind}>
                  <dt className="font-semibold">{entry.name}</dt>
                  <dd className="mt-0.5 text-ink-2">{entry.description}</dd>
                </div>
              ))}
            </dl>
          </div>
        </section>

        <section className="border-t border-line bg-panel">
          <div className="mx-auto flex max-w-[1200px] flex-wrap items-center justify-between gap-6 px-5 py-14 sm:px-8">
            <div>
              <h2 className="text-3xl font-semibold tracking-tight">
                Run your first evaluation without a key
              </h2>
              <p className="mt-2 max-w-[60ch] text-ink-2">
                A built-in reference agent and seven example datasets let you try the whole flow first.
              </p>
            </div>
            <div className="flex flex-wrap gap-3">
              <Button asChild variant="primary" size="lg">
                <Link href="/register">Create account</Link>
              </Button>
              <Button asChild size="lg">
                <a href={REPOSITORY}>Host it yourself</a>
              </Button>
            </div>
          </div>
        </section>
      </main>
      <footer className="border-t border-line">
        <div className="mx-auto flex max-w-[1200px] flex-wrap items-center justify-between gap-4 px-5 py-8 text-ink-2 sm:px-8">
          <Logo />
          <nav aria-label="Footer" className="flex flex-wrap gap-6">
            <Link href="/docs" className="hover:text-ink">
              Documentation
            </Link>
            <a href="/api/docs" className="hover:text-ink">
              API reference
            </a>
            <a href={REPOSITORY} className="hover:text-ink">
              GitHub
            </a>
            <a href={`${REPOSITORY}/blob/main/docs/security.md`} className="hover:text-ink">
              Security
            </a>
          </nav>
        </div>
      </footer>
    </>
  );
}

/** The product in one picture: the same cases, before and after a change. Values are from the sample workspace. */
function Verdict() {
  return (
    <figure className="mt-14">
      <div className="space-y-6 border-y border-line py-7">
        <Row
          title="Last good version"
          note="12 of 12 cases passed"
          strip="pppppppppppp"
          status="passed"
          label="Released"
        />
        <Row
          title="New version"
          note="9 of 12 cases passed"
          strip="ppppppppfffp"
          status="failed"
          label="Do not release"
        />
      </div>
      <figcaption className="mt-3 text-[13px] text-ink-3">
        Each bar is one question to a sample knowledge assistant. A smaller search index in the new version
        lost three answers.
      </figcaption>
    </figure>
  );
}

function Row({
  title,
  note,
  strip,
  status,
  label,
}: {
  title: string;
  note: string;
  strip: string;
  status: string;
  label: string;
}) {
  return (
    <div className="grid items-end gap-x-8 gap-y-3 md:grid-cols-[190px_1fr_130px]">
      <div>
        <p className="font-semibold">{title}</p>
        <p className="text-ink-2">{note}</p>
      </div>
      <CaseStrip strip={strip} hero />
      <div className="md:text-right">
        <StatusBadge status={status} label={label} />
      </div>
    </div>
  );
}

function Shot({ src, alt, priority }: { src: StaticImageData; alt: string; priority?: boolean }): ReactNode {
  return (
    <Image
      src={src}
      alt={alt}
      priority={priority}
      sizes="(min-width: 1200px) 1136px, 100vw"
      className="mt-8 w-full rounded-lg border border-line-strong"
    />
  );
}
