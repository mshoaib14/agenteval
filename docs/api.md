# API

- Base path: `/api/v1`, on the same address as the app.
- Interactive reference: `/api/docs`. Schema: `/api/openapi.json`, also in [openapi.json](openapi.json).

## Authentication

**Scripts and pipelines** use an API key, created under Developer > API keys:

```bash
curl https://agenteval.example.com/api/v1/projects \
  -H "Authorization: Bearer $AGENTEVAL_API_KEY"
```

A key belongs to one organization and has scopes: `read`, `evaluate` (start and cancel runs) and `write` (change projects,
datasets and profiles). No key can manage members, credentials or other keys.

**People** sign in with `POST /auth/login`. The answer holds an access token for 15 minutes; the refresh token arrives as
an HttpOnly cookie. Requests with a user token also need `X-Organization-Id`.

| Role | Can |
| --- | --- |
| Viewer | Read everything except the audit log, invitations and API keys |
| Developer | Also change projects, datasets and profiles, and run evaluations |
| Admin | Also manage members, credentials, webhooks, environments and API keys |
| Owner | Also delete the organization and appoint owners |

## Conventions

Lists take `limit` (default 25, at most 200) and `offset`:

```json
{ "items": [], "total": 0, "limit": 25, "offset": 0 }
```

Errors always have one shape. `code` is stable; `request_id` is also in the `X-Request-Id` header and in the logs.

```json
{
  "error": {
    "code": "validation_error",
    "message": "name: Field required",
    "details": [{ "field": "name", "message": "Field required" }],
    "request_id": "0f6a…"
  }
}
```

| Status | Meaning |
| --- | --- |
| 401 | Missing, expired or revoked credentials |
| 403 | Signed in, but not allowed |
| 404 | Does not exist, or belongs to another organization |
| 409 | Conflicts with the current state, such as a duplicate name |
| 413 | Request larger than 10 MB |
| 422 | Invalid input; `details` lists the fields |
| 429 | Rate limit. Wait for `Retry-After` seconds |

## Examples

Create a project, a dataset and a case:

```bash
API=http://localhost:3000/api/v1
AUTH="Authorization: Bearer $AGENTEVAL_API_KEY"

curl -X POST $API/projects -H "$AUTH" -H "Content-Type: application/json" \
  -d '{"name": "Support assistant", "type": "rag_app"}'

curl -X POST $API/datasets -H "$AUTH" -H "Content-Type: application/json" \
  -d '{"name": "Policy questions", "category": "rag", "project_id": "PROJECT_ID"}'

curl -X POST $API/datasets/DATASET_ID/cases -H "$AUTH" -H "Content-Type: application/json" \
  -d '{"input": "When can items be returned?", "reference_answer": "Within 30 days of delivery."}'
```

Create a profile and run it. The idempotency key makes it safe to repeat the request.

```bash
curl -X POST $API/profiles -H "$AUTH" -H "Content-Type: application/json" -d '{
  "name": "Release gate",
  "project_id": "PROJECT_ID",
  "dataset_id": "DATASET_ID",
  "settings": {
    "metrics": [{"key": "answer_correctness", "threshold": 0.8}],
    "gates": [{"metric": "pass_rate", "operator": ">=", "value": 0.9}]
  }
}'

curl -X POST $API/runs -H "$AUTH" -H "Content-Type: application/json" \
  -H "Idempotency-Key: nightly-2026-01-05" -d '{"profile_id": "PROFILE_ID"}'
```

Read the outcome:

```bash
curl $API/runs/RUN_ID -H "$AUTH"
curl "$API/runs/RUN_ID/results?status=failed" -H "$AUTH"
curl "$API/runs/RUN_ID/export?format=csv" -H "$AUTH" -o results.csv
```

`format` is `json`, `csv` or `junit`. Pipelines should use the smaller `/ci/evaluations` endpoints instead; see
[github-actions.md](github-actions.md).

## Webhooks

Create them under Integrations. Events: `run.completed`, `run.failed`, `run.cancelled`, `regression.detected`.

| Header | Content |
| --- | --- |
| `X-AgentEval-Event` | Event name |
| `X-AgentEval-Delivery` | Id that stays the same when the delivery is repeated |
| `X-AgentEval-Timestamp` | Unix time |
| `X-AgentEval-Signature` | `sha256=` and the HMAC-SHA256 of `timestamp + "." + body` with your secret |

Answer with a 2xx status. Anything else is tried again, up to five times. Code to check the signature is on the
Documentation page of the app.
