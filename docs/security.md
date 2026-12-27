# Security

What AgentEval does to protect accounts, credentials and tenants, and what it leaves to you. The reasoning per threat is
in the [threat model](threat-model.md).

## Accounts and sessions

- Passwords are hashed with Argon2id. A sign-in takes the same work whether or not the account exists.
- Access tokens last 15 minutes and stay in the browser's memory. Refresh tokens are HttpOnly, SameSite=Strict cookies
  limited to `/api/v1/auth`.
- Refresh tokens are used once. Using an old one again, outside a 15-second allowance for parallel requests, ends the
  whole session family. Signing out ends access at once.
- Sign-in, registration and password routes are limited to 20 requests a minute per address.

## API keys

Random, stored only as a hash, shown once, with scopes and an optional expiry. No key can manage members, credentials,
webhooks or other keys.

## Tenant isolation

Request handlers read tenant data through `TenantRepository`, which adds the organization to every query. Another
tenant's id gives the same 404 as an id that does not exist. A test calls every route with foreign ids.

Isolation is enforced in the application. PostgreSQL row-level security is not used.

## Stored credentials

Provider keys, integration tokens and webhook secrets are encrypted with Fernet (AES-128-CBC and HMAC-SHA256) using
`AGENTEVAL_ENCRYPTION_KEYS`. The API returns only a short hint. Credentials are decrypted when a call is made and removed from
logs and error messages.

**Test cases, answers and traces are stored unencrypted**, because they must be searched and shown. Do not import real
customer data that you may not store.

## Requests to addresses you enter

Endpoints, webhooks and MCP servers go through one guarded client:

- https only, no credentials in the URL, redirects not followed, answers limited in size;
- the host is resolved once, every address must be public, and the connection goes to the checked address, so DNS
  cannot change in between;
- operators can allow named private hosts, or restrict calls to a list.

## Untrusted content

Model answers, documents and tool results are treated as hostile text.

- They are shown as plain text; no HTML from them is rendered. A strict Content-Security-Policy with nonces backs this up.
- User-written patterns run with a time limit.
- CSV exports neutralise cells that a spreadsheet would run as a formula.
- Judges are told to treat the material as data. This lowers the risk of manipulation but does not remove it.

## What AgentEval never does

- Run code from a dataset, prompt, Promptfoo file or MCP server.
- Call real tools during an evaluation. Built-in targets use simulated results.
- Repeat a request to your application unless you marked it as safe to repeat.

If you test your own HTTP endpoint, your application decides what a request does. Use a test environment.

## Security tests

The scans check nine kinds of attack with built-in probes and harmless markers. A pass means that *these probes* did not
succeed. It is not proof that an application is safe.

## Audit log

Changes to members, credentials, keys, projects, profiles, policies, datasets, cases and baselines are recorded with who, when and from which
address. Admins read it under Settings. It covers changes, not reads.

## Known advisories in dependencies

`npm audit` and `pip-audit`, run on 27 December 2026, report two:

- **DOMPurify**, bundled inside the Monaco editor: a bypass of its `SAFE_FOR_TEMPLATES` option. Monaco does not use that
  option, and the newest Monaco release still contains the affected copy.
- **Pillow** (CVE-2026-137940), installed only with the optional Ragas metrics: a crash in `ImageMath`. AgentEval does not
  process images, and there is no fixed version yet.

Check again before you deploy.

## Not included

Two-factor sign-in, single sign-on, password reset by email, email verification, row-level security, retention rules, and
virus scanning of imports. Put an identity-aware proxy in front if you need stronger sign-in.

## Report a vulnerability

Use GitHub's private vulnerability reporting on this repository. Please do not open a public issue.
