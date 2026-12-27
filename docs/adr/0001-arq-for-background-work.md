# 1. ARQ for background work

**Decision.** Evaluations run in an ARQ worker. PostgreSQL records every job; Redis only carries the queue.

**Why.** An evaluation mostly waits for network calls, and all code is async. Celery would need a bridge between its
processes and asyncio. ARQ runs coroutines directly, needs only Redis, and has schedules built in.

**Cost.** ARQ has a small community and no dashboard. Recovery after a crash is our own code: heartbeats and a sweep, both
tested. The queue is used in three functions, so it can be replaced.
