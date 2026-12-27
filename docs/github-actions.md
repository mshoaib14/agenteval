# GitHub Actions

Fail a pull request when the AI application got worse.

```mermaid
sequenceDiagram
  participant G as GitHub Actions
  participant A as AgentEval
  participant T as Your application or model
  G->>A: start profile (commit, pull request)
  A->>T: run the cases
  A->>A: score, apply gates, compare with baseline
  loop until finished
    G->>A: get status
  end
  A-->>G: passed or not, gates, link
  G->>G: summary, report files, exit code
```

## Set up

1. In AgentEval, save a profile with the metrics and gates that a release must meet.
2. Set a good run as the project's baseline, so regressions are caught too.
3. Create an API key with the **read** and **evaluate** scopes.
4. In GitHub, save it as the repository secret `AGENTEVAL_API_KEY`.
5. Add the workflow:

```yaml
name: AgentEval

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
      - uses: mshoaib14/agenteval/integrations/github-action@main
        with:
          url: https://agenteval.example.com
          api-key: ${{ secrets.AGENTEVAL_API_KEY }}
          profile: Release gate
          report-dir: agenteval-report
      - uses: actions/upload-artifact@v4
        if: always()
        with:
          name: agenteval-report
          path: agenteval-report
```

GitHub's runners must be able to reach your AgentEval. For a private installation, use a self-hosted runner.

To test the code in the pull request, deploy it to a preview address first and point the profile's environment at it, or
create a project version in an earlier step and pass its id as `project-version-id`.

## Inputs and outputs

| Input | | |
| --- | --- | --- |
| `url`, `api-key`, `profile` | required | The profile's name or id |
| `model`, `project-version-id` | optional | Replace the profile's choice for this run |
| `timeout-seconds` | 1800 | How long to wait |
| `report-dir` | none | Where to write `report.json` and `junit.xml` |

Outputs: `run-id`, `run-url`, `passed`.

| Exit code | Meaning |
| --- | --- |
| 0 | Every blocking gate passed and nothing regressed |
| 1 | A blocking gate failed, the run regressed, or the run itself failed or was cancelled |
| 2 | The evaluation could not be started or read, or took longer than the time limit |

Running the same job again gives a new evaluation; a repeated request within one attempt does not.

## Other pipelines

The script `integrations/github-action/agenteval_gate.py` needs only Python and reads its settings from the environment.
Or use the two endpoints directly:

```bash
curl -X POST "$AGENTEVAL_URL/api/v1/ci/evaluations" \
  -H "Authorization: Bearer $AGENTEVAL_API_KEY" \
  -H "Idempotency-Key: $BUILD_ID" -H "Content-Type: application/json" \
  -d '{"profile": "Release gate", "source": {"commit_sha": "'"$COMMIT"'"}}'
```

Repeat `GET /api/v1/ci/evaluations/{id}` until `finished` is true, then use `passed`. The verdict includes the comparison
with the baseline.

## This repository

`.github/workflows/agenteval-gate.yml` runs the action from this repository. It does nothing until you set the variables
and secret named at the top of the file.
