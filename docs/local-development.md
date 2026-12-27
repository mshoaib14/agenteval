# Local development

You need Docker, Python 3.12 or newer with [uv](https://docs.astral.sh/uv/), Node 22 and make.

```bash
make install
```

```bash
make services migrate seed
```

Then run each of these in its own terminal:

```bash
make api
```

```bash
make worker
```

```bash
make web
```

Open <http://localhost:3000>. The API reference is at <http://localhost:3000/api/docs>.

If `docker compose up` is already running, its containers use the same ports. Stop them with `make down` first.

## Checks

```bash
make check
```

This runs the linters, type checks and all tests except end-to-end. Backend tests need `make services`. They create their
own databases and Redis keyspaces, so your local data is safe.

| Command | |
| --- | --- |
| `make test-backend` | Pytest, on a real PostgreSQL and Redis |
| `make test-frontend` | Vitest and Testing Library |
| `make e2e` | One full journey in a browser, against the app on port 3000 |
| `make format` | Format all code |
| `make docs` | Regenerate the API schema, its frontend types and the metric reference |

The end-to-end test needs a browser once: `cd frontend && npx playwright install chromium`.

No test calls a paid service. Providers, webhooks, GitHub, Langfuse and MCP are tested against local servers that speak
the same protocol (`backend/tests/fakes.py`).

## Where things are

```
backend/
  app/api            routes, permissions
  app/evaluation     engine, metrics, gates, regression, probes
  app/providers      OpenAI and Anthropic
  app/integrations   MCP, Langfuse, GitHub, Promptfoo, DeepEval, Ragas
  app/services       use cases
  app/workers        background jobs
  alembic            migrations
frontend/
  src/app            pages
  src/components     shared parts
  src/lib            API client, session, formatting
integrations/github-action
docs/
```

## Common changes

- **An API field**: change the Pydantic schema, then `make docs`. TypeScript shows what the frontend must follow.
- **A table**: change the model, then create a migration. See [database.md](database.md#migrations).
- **A metric**: see [evaluation-engine.md](evaluation-engine.md#add-a-metric).
