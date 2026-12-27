# Architecture

AgentEval runs an AI application against test cases, scores the answers, and decides whether a version may be released.

## Containers

```mermaid
flowchart LR
  person([Person]) -->|browser| web[Frontend<br/>Next.js]
  ci([CI pipeline]) -->|API key| web
  web -->|/api, same origin| api[API<br/>FastAPI]
  api --> pg[(PostgreSQL)]
  api -->|queue, rate limits| redis[(Redis)]
  redis --> worker[Worker<br/>ARQ]
  worker --> pg
  worker -->|cases| targets[Models or your endpoint]
  worker -->|results| tools[Webhooks, GitHub, Langfuse]
  api -->|connection tests, MCP discovery| targets
```

| Part | Does | Code |
| --- | --- | --- |
| Frontend | All screens, documentation, and the proxy that forwards `/api` to the API | `frontend/src` |
| API | Authentication, permissions, validation, reads and writes, starting runs | `backend/app/api` |
| Worker | Runs evaluations, compares with the baseline, delivers webhooks, recovers lost work | `backend/app/workers` |
| PostgreSQL | The only source of truth | `backend/app/models` |
| Redis | The job queue, rate-limit counters and the worker heartbeat. Losing it loses no results | |

The API and the worker are one image with two commands. They share the domain code and never call each other directly.

## Backend layers

```mermaid
flowchart TD
  endpoints[api/v1/endpoints<br/>HTTP, permissions] --> services[services<br/>use cases]
  workers[workers] --> engine
  services --> repo[repositories<br/>tenant filter]
  services --> engine[evaluation<br/>engine, metrics, gates, regression]
  engine --> providers[providers<br/>OpenAI, Anthropic]
  services --> integrations[integrations<br/>MCP, Langfuse, GitHub, Promptfoo]
  providers --> net[utils/outbound<br/>SSRF guard]
  integrations --> net
```

- `evaluation` holds the scoring rules. Metrics are plain functions over a case and a response, so they are tested
  without a database or network.
- `providers` hides each SDK behind one `ChatProvider` interface with one error type.
- Every address a user can enter is called through `utils/outbound`.

## Provider integration

```mermaid
flowchart LR
  engine[Engine] --> target{Target}
  target -->|provider: openai or anthropic| chat[ChatTarget<br/>prompt, retrieval, tool loop]
  target -->|provider: http| http[HttpTarget<br/>your application]
  target -->|none| ref[ReferenceTarget<br/>offline rules]
  chat --> cp[ChatProvider interface]
  cp --> openai[OpenAI adapter]
  cp --> anthropic[Anthropic adapter]
  engine --> judge[Judge]
  judge --> cp
```

## Tenant isolation

```mermaid
flowchart LR
  req[Request] --> auth{User token or<br/>API key}
  auth -->|user| member[Membership of<br/>X-Organization-Id]
  auth -->|key| org[Organization of the key]
  member --> ctx[Context<br/>organization, permissions]
  org --> ctx
  ctx --> perm{Permission<br/>for this route}
  perm -->|no| f403[403]
  perm -->|yes| repo[TenantRepository<br/>WHERE organization_id = ...]
  repo -->|other tenant's id| f404[404]
  repo -->|own row| ok[Row]
```

A test walks every route in the OpenAPI schema with ids from another organization and expects a 404
(`backend/tests/api/test_access.py`), so a new endpoint is covered as soon as it exists.

## Frontend

Pages are client components that read the API through TanStack Query. The access token lives in memory only; the refresh
token is an HttpOnly cookie. `src/proxy.ts` forwards `/api` at request time, so the browser sees one origin and one image
works in every environment. API types are generated from the OpenAPI schema (`make docs`).

Decisions and their reasons are in [adr/](adr/).
