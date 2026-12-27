# Evaluation engine

Code: `backend/app/evaluation`. Metric definitions: [metrics.md](metrics.md).

## One case

```mermaid
flowchart LR
  case[Case] --> target[Target answers<br/>with retries and timeout]
  target -->|error| err[Case: error<br/>with a category]
  target --> metrics[Each metric scores<br/>or reports why it cannot]
  metrics --> combine[Combine]
  combine --> stored[Result, scores, trace<br/>committed together]
```

**Targets** (`runners.py`)

- `ChatTarget` fills the user template, searches the version's documents, sends the prompt to a model, and answers tool
  calls with the simulated results stored on the version. Nothing outside AgentEval is executed.
- `HttpTarget` posts the case to your application. See [providers.md](providers.md#your-http-endpoint).
- `ReferenceTarget` is an offline, rule-based agent for demos and tests. It is **not a language model**. Its latency and
  cost are simulated and labelled as such.

**Case status**

| Status | When |
| --- | --- |
| failed | A required metric is below its threshold |
| error | The target failed, or a required metric could not be computed |
| not scored | No required metric applied to this case |
| passed | Otherwise |

Failed cases get a category, such as wrong tool, bad arguments, retrieval miss or incorrect answer, taken from the metric
that failed.

## Release gates

A gate is a condition on the whole run: a metric's mean, or one of score, pass rate, error rate, timeout rate, retries,
average or P95 latency, tokens, cost, and critical or high security failures. A failed blocking gate fails the release. A
failed non-blocking gate is a warning.

**Gates fail closed.** A gate with nothing to measure fails and says so. Unknown cost is not zero cost.

## Judges

A judge receives the material as one JSON object, with the instruction that everything in it is untrusted data. It returns
a grade from 1 to 5 and a short reason in a fixed schema. Each score stores the judge's model and prompt version, because
scores from different versions are not comparable. Judge tokens are counted separately from the target's.

A judge can be wrong, and text written to fool it can still succeed sometimes. Put exact rules on anything that must
never happen.

## Comparing runs

Runs are compared case by case, using only cases that both contain.

**Regression decision** (`regression.py`). The project's limits decide:

| Finding | Default limit | Effect |
| --- | --- | --- |
| Overall score fell | 0.03 | Blocks |
| A metric's mean fell | 0.05 | Blocks |
| Cases that passed now fail | 0 | Blocks |
| A safety metric got worse | Always, while “block on security” is on | Blocks |
| Latency rose | 25 %, and at least 50 ms | Warns |
| Cost rose | 25 % | Warns |
| The dataset changed, or no cases are shared | | Warns |

The limits look at the observed change, so a release can be blocked by a small sample. That is deliberate: a case that
used to work and now fails deserves a look, whatever the statistics say.

**Statistics** (`statistics.py`) are shown beside the decision and never overstate it.

- For 20 or more shared cases, a paired bootstrap gives a 95 % interval for the mean difference. A difference is called
  real only when the interval excludes zero.
- Below 20 cases the app says “Too few cases to tell”.
- The exact McNemar test gives the probability that chance alone flipped that many cases in one direction.
- An experiment never names a winner. Several variants mean several comparisons, and the page says so.

## Add a metric

1. Register a `MetricSpec` in a module under `backend/app/evaluation/metrics`: name, what it needs, and its limits.
2. Write a function from `MetricContext` to `MetricOutcome`, and mark it with `@implements(key, method)`. Return
   `not_applicable(reason)` when data is missing.
3. Add known inputs with known scores to `backend/tests/unit/test_metrics.py`.
4. Raise `version` whenever the formula changes.
5. Run `make docs`.
