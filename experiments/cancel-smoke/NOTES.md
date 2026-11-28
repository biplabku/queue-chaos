# term (graceful shutdown / cancellation) fault — smoke validation, 2026-11-28

Fault: SIGTERM → adapter runs the queue's own graceful shutdown with budget CHAOS_GRACE_MS (apalis: Monitor::run_with_signal
+ shutdown_timeout); in-flight jobs still running at the deadline are cancelled (futures dropped). Harness backstop SIGKILL at
grace+3s (never needed). Adapter emits CANCEL <id> from a drop guard when a job future is dropped before END.
asyncq has no shutdown API (run() -> !), so term = hard exit there; control only (own-crate rule).

apalis-redis 1.2.0, work 2000 ms, rate 5/s, 4 faults, seed 1, 100 jobs:
| run | stuck-ms | grace | TERM | CANCEL | lost | dup | dup_unexpl | concurrent | worker_exits |
|---|---|---|---|---|---|---|---|---|---|
| C2 none (baseline) | 8000 | - | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| B2 term (control) | 8000 | 5 s | 4 | 0 | 0 | 0 | 0 | 0 | 0 |
| A2 term (cancel) | 8000 | 0.5 s | 4 | 12 | 0 | 4 | 0 | 0 | 0 |
A2: all 12 cancelled jobs were redelivered and completed (0 lost) — apalis-redis recovers cancelled jobs.
CANDIDATE (not a finding yet): the 4 dups in A2 (jobs 7, 9, 20, 21) had already ENDed ~1.1 s BEFORE their worker got
SIGTERM, yet were re-run later (7 and 9 three times). Hypothesis: ack not yet persisted when the shutdown timeout fired, so
completed jobs went back to the queue. B2 (5 s grace) has 0 dups, consistent with that. Needs: isolate (single worker,
1 job, TERM at END+δ), several seeds, read apalis-redis ack path. Do NOT report until reproduced standalone.

Config artifact (discarded runs A/B/C): with stuck-ms 2000 (heartbeat 1 s × 2 missed) and 2 s jobs, healthy apalis workers
died with "Heartbeat failed: worker not registered" even with no fault. Clean at stuck-ms 8000. Possible separate apalis
issue (healthy worker deregistered when jobs ≈ orphan window) — unverified; investigate later, don't claim.
