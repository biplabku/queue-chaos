# graphile-worker 0.18.0: jobs aborted by graceful shutdown stay locked (4 h) instead of being failed/retried

run.sh: one worker, concurrency 4, 4 jobs of 8 s, SIGTERM 2 s after they start, gracefulShutdownAbortTimeout 1 s
(the D10 runs used 5 s, the default, with the same result). The job handler rejects when `helpers.abortSignal` fires.
After the worker exits, the script reads `graphile_worker._private_jobs`, then runs a second worker for 30 s.

| adapter variant | locked after shutdown | still there after 2nd worker ran 30 s |
|---|---|---|
| default signal handling (`noHandleSignals: false`, no own handlers) | 4/4 in 4/4 trials | 4/4 |
| queue-chaos adapter (own SIGTERM: `await runner.stop()` then `process.exit(0)`) | 4/4 | 4/4 |
| same, without `process.exit` | 4/4 | 4/4 |
| default + worker awaits `failJob`/`completeJob` (patch below) | 0/4 in 4/4 trials (last_error "aborted", run_at +3 s) | 0 (all re-run and completed) |

The worker logs `Failed task N (chaos, ..., attempt 1 of 25) with error 'aborted'` but no failure is written
(attempts=1, locked_at set, last_error empty), so the jobs wait for the 4 h stale-lock sweep.
Cause: src/worker.ts calls `failJob(...)` / `completeJob(job)` without awaiting, so the pool shuts down and the
process exits before the unbatched outcome write runs. Checked against main (b6d167b0, 2026-11-25): same code.
Patch used (dist/worker.js): `failJob({` -> `await failJob({`, `completeJob(job);` -> `await completeJob(job);`.
Trial results: summary.txt (t2-t4) + out-default.txt / out-fixed.txt (t1).
