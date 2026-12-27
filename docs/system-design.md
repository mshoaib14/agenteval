# System design

How a run moves through the system, and what happens when something fails.

## Life of an evaluation

```mermaid
stateDiagram-v2
  [*] --> queued: profile frozen, cases snapshotted
  queued --> running: worker claims the run
  running --> completed: all cases have a result
  running --> failed: cannot continue
  queued --> cancelled
  running --> cancelled: cancel requested
  completed --> [*]
  failed --> [*]
  cancelled --> [*]
```

A run fails when the target rejects the credentials, the time limit passes, or its worker crashes too often. Failed
*cases* do not fail the run.

1. **Start.** The API resolves the profile into a self-contained configuration: prompt, tools, documents, model, metrics,
   thresholds, gates and prices. It is stored on the run and never changes, so an old result can always be explained.
2. **Snapshot.** The run points to an immutable copy of the dataset. A new copy is made only when the content hash
   changed.
3. **Queue.** The run is committed first, then queued. If Redis is down the run stays queued and is picked up later.
4. **Execute.** The worker sends cases with bounded concurrency, scores each answer, and commits each case on its own.
5. **Finish.** Totals, gates and the gate decision are stored together with the final status.
6. **After.** The run is compared with the project's baseline. Then webhooks, the GitHub status and the Langfuse export
   run independently, so one broken integration cannot stop the others.

## Background processing

```mermaid
sequenceDiagram
  participant C as Client
  participant A as API
  participant P as PostgreSQL
  participant R as Redis
  participant W as Worker
  C->>A: POST /runs (Idempotency-Key)
  A->>P: run + frozen config
  A->>R: enqueue
  A-->>C: 202 queued
  W->>R: take job
  W->>P: claim the run
  loop each case, N at once
    W->>W: call target, score
    W->>P: commit result, heartbeat
  end
  W->>P: totals, gates, comparison
  C->>A: GET /runs/{id} until finished
```

| Failure | What happens |
| --- | --- |
| Same request sent twice | The `Idempotency-Key` returns the first run |
| Two workers take one run | The claim is one conditional update; the second worker skips it |
| Worker dies | After `AGENTEVAL_RUN_STALE_AFTER_SECONDS` (120) without a heartbeat, a sweep queues the run again. It continues with the cases that have no result. After `AGENTEVAL_RUN_MAX_ATTEMPTS` (3) it fails with an explanation |
| Redis loses the queue | The sweep finds runs that are queued in PostgreSQL but not in Redis |
| Target times out or answers 5xx | Retried with exponential backoff, up to the profile's limit. Your own HTTP endpoint is retried only when you marked it safe to repeat, or when the connection was never made |
| Target rejects the credentials | The run stops at once instead of failing every case |
| Judge fails | The metric is retried, then recorded as an error. Other metrics keep their scores |
| Webhook receiver is down | Five attempts, 10 s to 4.5 min apart, with the same delivery id |

## Limits

- Cases at once: set per profile, capped by `AGENTEVAL_MAX_CASE_CONCURRENCY` (20).
- Runs at once per worker: `AGENTEVAL_WORKER_MAX_JOBS` (4). Add worker replicas for more.
- Run time: `AGENTEVAL_RUN_TIMEOUT_SECONDS` (7200).
- Request size 10 MB, imports of 8 MB and 10,000 cases, lists of at most 200 items per page.

## Consistency

Results, totals and progress live only in PostgreSQL. The progress shown in the app is read from there by polling once a
second while a run is active; there is no second channel that could disagree with the database.
