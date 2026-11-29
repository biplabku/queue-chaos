# Solid Queue 1.7.2 (async mode): a running job is released and run again concurrently after a Postgres restart

Command (1 worker process, 4 threads, async supervisor; 1 job of 20 s + 400 jobs of 50 ms churning; one
`docker restart` of Postgres ~1 s into the churn):

```
WORKERS=1 CHAOS_CONCURRENCY=4 CHAOS_STUCK_MS=60000 NLONG=1 NSHORT=400 WORK_MS=20000 SHORT_MS=50 D=3 TAIL_S=30 ./run.sh <tag>
```

| Trial | FinalizationError logged | Long job (id 0) runs | Overlap |
|---|---|---|---|
| 1 | 3 | 2: 0.0–20.0 s and 5.0–25.0 s | 15 s concurrent |
| 2 | 0 | 1 | — |
| 3 | 2 | 2: 0.0–20.0 s and 5.0–25.0 s | 15 s concurrent |
| 4 | 3 | 2: 0.0–20.0 s and 5.1–25.1 s | 15 s concurrent |
| 5 | 3 | 2: 0.0–20.0 s and 5.0–25.1 s | 15 s concurrent |

(times relative to the first START; restart at ~1.5 s; second run starts ~3.4 s after Postgres is back, i.e. after
shutdown_timeout = 3 s.) Short jobs that also show 2 STARTs are the ones whose finalize failed; that re-run after
completion is the intended behaviour from #821 and not the issue here.

Harness context: restart-only runs (results-restart/solid_queue, 10 restarts/run, 30 jobs/s) gave 7/5/2 concurrent
re-runs of long jobs in 3 seeds; the 20-seed mixed-fault run flagged it first.

Path in 1.7.2: a job finishing as Postgres terminates connections can't be finalized →
`ClaimedExecution#finalizing` raises `FinalizationError` (UnrecoverableError) → `Pool#handle_unrecoverable_error` →
`Worker#request_termination` → `Worker#shutdown` waits `shutdown_timeout` for the pool → `deregister` →
`Process#destroy!` → `after_destroy :release_all_claimed_executions` releases every claim of this worker, including
jobs its pool threads are still running. In async mode the supervisor replaces the worker inside the same process and
the old pool threads keep running, so the released job is claimed and started again while the first execution
continues. Fork mode not tested (forking segfaults libpq on this macOS machine); there the worker process exits after
the timeout, so I'd expect an interrupted re-run rather than overlap.
