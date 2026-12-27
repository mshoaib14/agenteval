# Deployment

Docker Compose on one server is the supported way. The two images also run on any container platform.

## With Docker Compose

1. Get the code on the server and create the settings:

   ```bash
   cp .env.example .env
   ```

2. Fill in `.env`:

   | Setting | Value |
   | --- | --- |
   | `AGENTEVAL_ENVIRONMENT` | `production`. The app then refuses to start with development keys |
   | `AGENTEVAL_SECRET_KEY` | Output of `openssl rand -base64 48` |
   | `AGENTEVAL_ENCRYPTION_KEYS` | Output of `openssl rand -base64 32 \| tr '+/' '-_'`. **Keep a copy.** Without it, stored credentials are lost |
   | `AGENTEVAL_PUBLIC_URL` | The https address people open |
   | `AGENTEVAL_COOKIE_SECURE` | `true` |
   | `POSTGRES_PASSWORD` | Long, letters and digits only. Set it before the first start |
   | `AGENTEVAL_DEMO_MODE` | `false` |
   | `AGENTEVAL_TRUST_PROXY_HEADERS` | `true`, together with the next step |

3. Put a reverse proxy with https in front of port 3000. It must **set** `X-Forwarded-For` to the client's address. Only
   the frontend needs to be reachable; it forwards `/api`. With nginx:

   ```nginx
   location / {
     proxy_pass http://127.0.0.1:3000;
     proxy_set_header Host $host;
     proxy_set_header X-Forwarded-For $remote_addr;
     proxy_set_header X-Forwarded-Proto https;
     proxy_read_timeout 120s;
     client_max_body_size 10m;
   }
   ```

4. Start it:

   ```bash
   docker compose up --build --detach --wait
   ```

5. Register the first account, which becomes the owner of its organization. If only invited people should join, set
   `AGENTEVAL_REGISTRATION_ENABLED=false` and start again.

Without a trusted proxy header, all visitors share one rate limit for signing in, because the API then sees only the
frontend's address.

## On another platform

| Service | Image | Command | Needs |
| --- | --- | --- | --- |
| Migration, before each release | backend | `alembic upgrade head` | PostgreSQL |
| API | backend | default | PostgreSQL, Redis |
| Worker | backend | `arq app.workers.main.WorkerSettings` | PostgreSQL, Redis, internet |
| Frontend | frontend | default | `API_INTERNAL_URL` |

- `AGENTEVAL_DATABASE_URL` looks like `postgresql+asyncpg://user:password@host:5432/name`.
- Probes: `/api/v1/health` for liveness, `/api/v1/health/ready` for readiness.
- API, worker and frontend keep no state on disk and can be replicated. Give the worker at least 30 seconds to stop.
- Use Redis with persistence. Queued runs also survive without it, but start later.

## Upgrade

```bash
git pull && docker compose up --build --detach --wait
```

Migrations run first. Back up the database before upgrading; see the [runbook](runbook.md).

## Observability

- **Logs** are JSON on standard output, with request, organization and run ids.
- **Traces**: set `AGENTEVAL_OTEL_EXPORTER_OTLP_ENDPOINT` to an OTLP/HTTP collector. Each run is a trace with one span per
  case, and the run page shows the trace id. Without an endpoint nothing is sent.
