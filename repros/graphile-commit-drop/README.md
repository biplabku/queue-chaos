# graphile-worker 0.18.0: replayed failJob after commit-then-drop (follow-up to graphile/worker#662)

Question (outside comment on #662, 2026-12-09): if Postgres commits a job outcome and the connection drops before
the worker sees the reply, can retrying the write count the same failed attempt twice?

Setup: run.mjs. Graphile 0.18.0 + the #662 retry patch (../graphile-restart). Postgres 16 (docker). A TCP proxy
forwards each job's first failJob to Postgres and drops the connection when the reply comes back, so the write is
committed but the worker gets "Connection terminated unexpectedly" and withRetries replays it (1.5-4.5 s later).
A BEFORE UPDATE trigger logs every failJob write with the row state it landed on. Task: attempt 1 throws, attempt 2
sleeps workMs then succeeds. maxAttempts 5, pollInterval 200 ms, 20 jobs per trial.

| build | conc | attempt-2 ms | trials | replays that hit the re-locked attempt 2 | jobs run again after/while attempt 2 ran |
|---|---|---|---|---|---|
| retry patch | 4 | 10000 | 1 | 3/20 | 0 (all slots busy) |
| retry patch | 20 | 15000 | 4 | 13, 9, 13, 11 /20 | 8, 6, 8, 9 (sequential: attempt 3 starts ~20 ms before attempt 2's delete) |
| retry patch | 40 | 15000 | 3 | 7, 15, 9 /20 | 7, 15, 9 (overlapping with attempt 2) |
| retry patch + attempts guard | 40 | 15000 | 3 | 0 | 0 |
| no drops (control) | 4 | 10000 | 1 | 0 | 0 |

Attempt count: not double counted. attempts only increments in get_job; the replay matches
`id and locked_by = <pool id>` only. Mechanism: failJob isn't awaited (worker.ts), so the worker locks the job again
after its exp(1)=2.7 s backoff; the replay then matches attempt 2's lock (same pool id), writes attempt 1's error,
pushes run_at by exp(2), and clears the lock while attempt 2 runs -> another slot runs it again.
completeJob deletes by id only, so it does not catch this either.

Guard tested: pass job.attempts in the failJob JSON and add `and attempts = (el->>'attempts')::int` to both
failJob updates: attempt-guard.diff (applied to dist/sql/failJobs.js of the patched build for the FIX runs).
Setup: `ln -s ../graphile-restart/adapter-patched/node_modules node_modules`, postgres:16 on port 55432 (pw "pw").

Scope: stock 0.18.0 does not replay these writes (the error is non-retryable and the worker exits, #662), so this
shows up once the #662 retry is added. Stock already retries ETIMEDOUT/EHOSTUNREACH, which could in principle hit the same
path; not tested. Checked vs main 097ea491 (2026-12-01): same failJob SQL, same retry list.
Raw: results.jsonl (one line per trial; FIX = guarded build). Mac awake via caffeinate -is.
