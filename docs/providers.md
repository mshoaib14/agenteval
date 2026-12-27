# Providers

A provider answers test cases, judges answers, or both. Without one, AgentEval uses its built-in reference agent and
rule-based metrics. Add providers under Developer > Integrations; only admins can.

| Provider | Test with it | Judge with it | You need |
| --- | --- | --- | --- |
| OpenAI | Yes, Responses API | Yes | API key |
| OpenAI-compatible server | Yes, if it supports the Responses API | Yes, with JSON schema output | Key and base URL |
| Anthropic | Yes, Messages API | Yes | API key |
| Your HTTP endpoint | Yes | No | An https address, optionally a token |

Keys are encrypted before they are stored, are never sent back, and show only their last characters. **Test**
makes the cheapest authenticated call and does not run a model.

## Models and prices

Enter the exact model id your account can use. Costs are estimates: tokens multiplied by the list prices in
`backend/app/providers/pricing.py`. A model that is not in that list has **no** cost, shown as empty rather than as zero.
Give your own prices in the provider's `config.prices` through the API:

```json
{ "config": { "prices": { "my-model": { "input": 1.5, "output": 6.0 } } } }
```

Prices are USD per million tokens. A gate on cost fails when the cost is unknown.

## Your HTTP endpoint

The most faithful test, because it runs your whole application. AgentEval sends one request per case:

```http
POST /evaluate
Authorization: Bearer <your token>
Idempotency-Key: <run id>-<case number>
Content-Type: application/json

{
  "input": "When can items be returned?",
  "context": [{ "id": "returns", "text": "Items can be returned within 30 days." }],
  "metadata": {}
}
```

Answer with JSON. Only `output` is required:

```json
{
  "output": "Within 30 days of delivery.",
  "contexts": [{ "id": "returns", "text": "Items can be returned within 30 days." }],
  "tool_calls": [{ "name": "lookup_order", "arguments": { "id": "A-1" }, "ok": true, "result": {} }],
  "usage": { "input_tokens": 212, "output_tokens": 18, "cost_usd": 0.0004 }
}
```

`contexts` enables the retrieval metrics, `tool_calls` the tool metrics, and `usage` tokens and cost.

- **Use a test environment.** AgentEval cannot stop your application from acting on what it is asked.
- A failed request is repeated only when you mark the endpoint as safe to repeat. The idempotency key is the same on each
  attempt, so your application can recognise a repeat.
- Private addresses are blocked. An operator can allow named hosts with `AGENTEVAL_OUTBOUND_PRIVATE_HOSTS`.
- Set a different address per environment on the project's Environments tab.

## DeepEval and Ragas

Both are installed in the Docker image and add metrics that use your judge. Their telemetry is switched off. Build with
`--build-arg FRAMEWORKS=""` for a smaller image without them. Locally, install them with `uv sync --all-extras`.

## Promptfoo

Import a Promptfoo YAML config into a dataset, or export a dataset as one. AgentEval reads the inline `tests` of a config:
variables, and assertions that have an equivalent. It never runs JavaScript or Python from the file or loads files it
refers to. What cannot be converted is reported during the import. The Promptfoo command line is not needed.

## Langfuse

Add the public and secret key. Every finished run is exported as one trace per case with one score per metric. Trace ids
come from the run, so a repeated export overwrites instead of duplicating.

## GitHub commit status

Add a token with the “Commit statuses” permission, and optionally limit it to one repository. Runs that carry a repository
and commit, as pipeline runs do, get a status with the verdict and a link.

## Add a provider

Implement the `ChatProvider` protocol in `backend/app/providers/base.py` (`complete`, `validate`, `aclose`), map its errors
to `ProviderError`, add it to `factory.py` and to `CATALOG` in `frontend/src/lib/integrations.ts`, and test it against the
local server in `backend/tests/fakes.py`.
