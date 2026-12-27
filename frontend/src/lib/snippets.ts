import { REPOSITORY } from "./links";

const ACTION = `${REPOSITORY.replace("https://github.com/", "")}/integrations/github-action@main`;

export const workflow = (url: string) => `name: AgentEval

on:
  pull_request:

permissions:
  contents: read

jobs:
  evaluate:
    runs-on: ubuntu-latest
    timeout-minutes: 30
    # Secrets are not available to pull requests from forks.
    if: github.event.pull_request.head.repo.full_name == github.repository
    steps:
      - uses: ${ACTION}
        with:
          url: ${url}
          api-key: \${{ secrets.AGENTEVAL_API_KEY }}
          profile: Support smoke test
          report-dir: agenteval-report
      - uses: actions/upload-artifact@v4
        if: always()
        with:
          name: agenteval-report
          path: agenteval-report
`;

export const curlRun = (url: string) => `# Start a run. The key makes a repeated request return the same run.
curl -X POST ${url}/api/v1/ci/evaluations \\
  -H "Authorization: Bearer $AGENTEVAL_API_KEY" \\
  -H "Idempotency-Key: build-1042" \\
  -H "Content-Type: application/json" \\
  -d '{"profile": "Support smoke test"}'

# Poll until "finished" is true, then read "passed".
curl ${url}/api/v1/ci/evaluations/RUN_ID \\
  -H "Authorization: Bearer $AGENTEVAL_API_KEY"`;

export const endpointExample = `POST https://your-app.example.com/evaluate
Authorization: Bearer <the token you stored>
Idempotency-Key: <unique per attempt>

{
  "input": "Can I return a lamp after 20 days?",
  "context": [{"id": "returns", "text": "Items can be returned within 30 days."}],
  "metadata": {}
}

200 OK

{
  "output": "Yes, within 30 days of delivery.",
  "contexts": [{"id": "returns", "text": "Items can be returned within 30 days."}],
  "tool_calls": [
    {"name": "lookup_order", "arguments": {"order_id": "A-1042"}, "ok": true, "result": {"age_days": 20}}
  ],
  "usage": {"input_tokens": 212, "output_tokens": 18, "cost_usd": 0.0004}
}`;

export const caseExample = `{
  "name": "Return within the window",
  "input": "Can I return a lamp after 20 days?",
  "reference_answer": "Yes, within 30 days of delivery.",
  "expected_documents": ["returns"],
  "expected_tool_calls": [{"name": "lookup_order", "arguments": {"order_id": "A-1042"}}],
  "criteria": {
    "must_include": ["30 days"],
    "must_not_include": ["exchange only"],
    "forbidden_tools": ["cancel_order"],
    "expected_behavior": "answer"
  },
  "tags": ["returns"]
}`;

export const webhookExample = `import hashlib, hmac, time

def is_from_agenteval(secret: str, headers: dict, body: bytes) -> bool:
    timestamp = headers["X-AgentEval-Timestamp"]
    if abs(time.time() - int(timestamp)) > 300:
        return False  # too old, possibly replayed
    signed = timestamp.encode() + b"." + body
    expected = "sha256=" + hmac.new(secret.encode(), signed, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, headers["X-AgentEval-Signature"])`;
