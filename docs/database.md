# Database

PostgreSQL 16. Models are in `backend/app/models`, migrations in `backend/alembic/versions`.

## Main relations

```mermaid
erDiagram
  organizations ||--o{ organization_memberships : has
  users ||--o{ organization_memberships : has
  organizations ||--o{ projects : owns
  projects ||--o{ project_versions : has
  datasets ||--o{ test_cases : contains
  datasets ||--o{ dataset_versions : "frozen as"
  dataset_versions ||--o{ dataset_version_cases : contains
  projects ||--o{ evaluation_profiles : has
  evaluation_profiles |o--o{ evaluation_runs : starts
  dataset_versions ||--o{ evaluation_runs : "scored on"
  evaluation_runs ||--o{ evaluation_results : has
  evaluation_results ||--o{ metric_results : has
  evaluation_runs ||--o{ security_findings : reports
  baseline_comparisons ||--o{ regression_findings : lists
  evaluation_runs ||--o{ baseline_comparisons : "baseline or candidate"
  experiments ||--o{ experiment_variants : has
  experiment_variants ||--|| evaluation_runs : is
```

## Tables

### Identity

| Table | Holds |
| --- | --- |
| `organizations` | A tenant. Holds the plan and the monthly case quota |
| `users` | People. Email and Argon2id password hash |
| `organization_memberships` | Role of a user in an organization |
| `invitations` | One-use, expiring invitations. Only the token's hash is stored |
| `refresh_sessions` | Rotating refresh tokens, grouped in families |
| `api_keys` | Hash, visible prefix and scopes |
| `audit_events` | Who changed what, from which address |

### Workspace

| Table | Holds |
| --- | --- |
| `projects` | An application under test, its regression limits and baseline run |
| `project_versions` | Immutable prompt, tools, documents and settings |
| `project_environments` | Development, staging and production targets |
| `datasets` | Editable collections of cases |
| `test_cases` | The current cases of a dataset |
| `dataset_versions` | Immutable snapshots, identified by content hash |
| `dataset_version_cases` | The cases of a snapshot |

### Connections

| Table | Holds |
| --- | --- |
| `encrypted_secrets` | Ciphertext and a short hint. Never returned |
| `provider_configs` | OpenAI, Anthropic and HTTP connections |
| `integrations` | Langfuse, DeepEval, Ragas, Promptfoo, GitHub and MCP |
| `webhooks` | Receivers and the events they want |
| `webhook_deliveries` | One row per event and receiver, with attempts |

### Evaluation

| Table | Holds |
| --- | --- |
| `metric_definitions` | Catalogue of metrics, synced from code at start |
| `evaluation_profiles` | Saved metrics, gates and execution settings |
| `security_policies` | Custom patterns, tools and limits for scans |
| `evaluation_runs` | One execution: frozen configuration, totals and gate decision |
| `evaluation_results` | One row per case: output, tool calls, context, trace, usage |
| `metric_results` | One row per score: method, threshold, reason, judge |
| `background_jobs` | Queued work, kept after Redis forgets it |
| `experiments` | A question tested with several variants |
| `experiment_variants` | Links an experiment to its runs |
| `baseline_comparisons` | Decision, explanation and the limits used |
| `regression_findings` | What changed, per metric or case |
| `security_findings` | Severity, evidence, fix and triage status |

## Conventions

- UUID primary keys; `created_at` and `updated_at` in UTC.
- Every tenant-owned row has `organization_id`, indexed, and is deleted with its organization.
- Runs keep their own copy of names and settings. Deleting a profile or provider does not change old results.
- JSONB is used for documents that are read as a whole: configuration, tool calls, traces and summaries. Anything that is
  filtered or aggregated has its own column.
- Unknown cost is `NULL`, never 0.

## Migrations

```bash
make migrate
```

After changing a model:

```bash
cd backend && uv run alembic revision --autogenerate -m "describe the change"
```

Read the generated file before you commit it. CI applies all migrations to an empty database, checks that they match the
models, and rolls them back.
