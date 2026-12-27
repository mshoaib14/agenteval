# Threat model

## What is worth protecting

1. Credentials for models, applications and other services.
2. Test data and answers, which may be confidential.
3. The verdict. If a gate can be fooled, a bad version ships.
4. The network that the server can reach.

## Trust boundaries

```mermaid
flowchart LR
  subgraph untrusted [Not trusted]
    browser[Browsers]
    ci[CI pipelines]
    data[Datasets, documents, model answers]
    urls[Endpoints, webhooks, MCP servers]
  end
  subgraph server [Your server]
    web[Frontend] --> api[API]
    api --> db[(PostgreSQL)]
    api --> redis[(Redis)]
    worker[Worker] --> db
    worker --> redis
  end
  browser --> web
  ci --> web
  data --> api
  worker --> urls
  api --> urls
```

PostgreSQL and Redis must be reachable only from the API and the worker.

## Threats

| Threat | Protection | What remains |
| --- | --- | --- |
| Guessing passwords | Argon2id, limits per address, equal timing | Many addresses at once. No two-factor sign-in |
| Stealing a session | Tokens in memory and HttpOnly cookies, single-use refresh, strict CSP | Malware on the person's device |
| Cross-site request forgery | Bearer tokens; the cookie is SameSite=Strict and used only for sign-in routes | |
| Reading another tenant's data | One tenant filter for all queries, a test of every route | A new query that bypasses the repository |
| A member doing more than their role allows | Permission declared on each route; nobody can grant a role above their own | |
| A leaked API key | Scopes, expiry, revocation, last use, audit log | Damage within its scopes until revoked |
| A stolen database | Credentials encrypted, passwords and tokens hashed | Test data and answers are readable |
| Reaching internal services through a URL | Guarded client with address checks and pinning | Hosts that an operator allowed |
| Forged webhooks | Signature over timestamp and body | Receivers must check it and refuse old timestamps |
| Malicious text in answers or documents | Shown as text, CSP, safe CSV | |
| Text that manipulates the judge | Material passed as marked data, fixed answer schema, exact rules for safety | A judge can still be fooled |
| Cheating the gate | Frozen configuration and dataset, gates fail closed, limits are changed only by people with write access and are logged | Someone with write access can weaken a gate |
| A malicious MCP server | Tools are copied, not called; manual calls need an allowlist; lengths are capped | Misleading descriptions |
| Slow patterns and large files | Time limit on patterns, size limits, quotas per month | An organization can fill its own quota |
| Overload | Rate limits, bounded concurrency and run time | If Redis is down, rate limits do not apply |
| A vulnerable dependency | Lockfiles | No automatic updates are configured |

## Assumptions

- The operator sets unique keys, uses https and keeps the database private.
- Everyone with the Developer role may change what a release is measured against.
- Demo mode gives anyone who can open the app access to the demo workspace. Turn it off for real use.
