# graphile-worker 0.18.0: a Postgres restart makes the worker exit

Setup: queue-chaos D10 cell, 3 worker processes x concurrency 4, 600 jobs at 20/s, Postgres 16 restarted 3 times
(`docker restart`) during a 30 s window, 150 s drain. Workers are not restarted by the harness. Adapter uses
graphile-worker defaults except pollInterval 200 ms (default completeJobBatchDelay -1 = unbatched).

| build | seeds | runs where all workers exited | lost (never completed) per run |
|---|---|---|---|
| 0.18.0 stock | 3 (+3 in D10) | 2/3 (2/3) | 0, 240, 184 (D10: 0, 240, 524) |
| + ECONNREFUSED retryable | 3 | 2/3 | 0, 156, 290 |
| + ECONNREFUSED, ECONNRESET, 57P01, "Connection terminated" retryable | 5 | 0/5 | 0 x5 |

Errors that end the worker (all thrown from `withPgClientFromPool` inside `withRetries` while recording a job's
outcome): `connect ECONNREFUSED`, `read ECONNRESET`, `Connection terminated unexpectedly` (no `code`).
`RETRYABLE_ERROR_CODES` (src/lib.ts) has 40001, 40P01, 57P03, EHOSTUNREACH, ETIMEDOUT only.
Per-run checker output: summary.txt. Patch: patch.diff (applied to dist/lib.js for the runs).

Checked 2026-11-29: main b6d167b0 has the same retry list and unbatched completion path; docs (error-handling, library, errors/peh) do not describe exiting on a DB restart as expected; adapter uses connectionString + awaits runner.promise as documented.
