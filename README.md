# AgentEval

Test AI agents, LLM applications and RAG systems before each release. AgentEval runs your application against saved test
cases, scores the answers, compares them with the last good version, and stops the release when something got worse.

![A regression report: the release is blocked, with the cases that broke](docs/images/regression.png)

## Try it

You need Docker with Compose.

```bash
git clone https://github.com/mshoaib14/agenteval.git && cd agenteval
```

```bash
docker compose up --build --detach --wait
```

Open <http://localhost:3000/login> and choose **Open the demo**. No account or API key is needed.

The demo data is marked as such. It was produced by the evaluation engine running a small **rule-based agent, not a
language model**, so its scores say nothing about any real model.

## What it does

- **Datasets** of test cases with expected answers, documents, tool calls and rules. Import and export JSON, JSONL
  and Promptfoo. Every run keeps the exact cases it used.
- **Targets**: OpenAI and Anthropic models with your prompt, tools and documents, or your own application over HTTP.
- **Metrics** for answers, retrieval, tool use, safety and operations. Each score says how it was made: exact rule,
  heuristic or judge model. DeepEval and Ragas metrics are optional. [All metrics](docs/metrics.md)
- **Release gates** such as “pass rate at least 90 %”. A gate without data fails.
- **Regression detection** against a baseline, down to the cases that broke.
- **Experiments** that compare prompts or models on the same cases, with confidence intervals.
- **Security scans** for prompt injection, leaks, unauthorized tool use and more.
- **CI**: a GitHub Action, and a script for other pipelines. [Set it up](docs/github-actions.md)
- **Teams**: organizations, four roles, API keys and an audit log.
- **Integrations**: webhooks, GitHub commit status, Langfuse and [MCP tool discovery](docs/mcp.md).

| | |
| --- | --- |
| ![One case with its scores](docs/images/case.png) | ![A security scan](docs/images/scan.png) |

## How it is built

```mermaid
flowchart LR
  you([Browser or CI]) --> web[Next.js] --> api[FastAPI] --> pg[(PostgreSQL)]
  api --> redis[(Redis)] --> worker[ARQ worker]
  worker --> pg
  worker --> target[Your application or a model]
```

Python 3.12, FastAPI, SQLAlchemy 2, PostgreSQL 16, Redis and ARQ. Next.js, React, TypeScript, Tailwind and Recharts.

## Evaluate your own application

1. Create an account and a project.
2. Add cases to a dataset, by hand or by import.
3. Under Integrations, connect a model provider or your [HTTP endpoint](docs/providers.md#your-http-endpoint).
4. Save a profile: the dataset, the metrics and the gates.
5. Run it, and set a good run as the baseline.
6. Run the same profile in [your pipeline](docs/github-actions.md).

## Documentation

| | |
| --- | --- |
| Use it | [API](docs/api.md), [metrics](docs/metrics.md), [providers](docs/providers.md), [GitHub Actions](docs/github-actions.md), [MCP](docs/mcp.md) |
| Run it | [Deployment](docs/deployment.md), [runbook](docs/runbook.md), [security](docs/security.md), [threat model](docs/threat-model.md) |
| Change it | [Local development](docs/local-development.md), [architecture](docs/architecture.md), [system design](docs/system-design.md), [evaluation engine](docs/evaluation-engine.md), [database](docs/database.md), [decisions](docs/adr/README.md) |

## Before you use it for real

- Follow [deployment](docs/deployment.md). The defaults are for one machine, with the demo open to anyone who can reach it.
- OpenAI, Anthropic, Langfuse and GitHub are tested against local servers that speak their protocols, **not against the
  live services**. Press **Test** after you add a key.
- There is no password reset by email, two-factor sign-in or single sign-on yet.

## License

[MIT](LICENSE)
