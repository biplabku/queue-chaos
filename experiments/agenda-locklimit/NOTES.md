# Agenda 6.2.8 (@agendajs/mongo-backend 4.0.5, mongo 7.0): jobs completed twice with default settings, no faults
Status: reproduced 3/3 trials, standalone (2026-11-28). Not yet reported upstream.

Setup: `adapters/agenda` (defaults except processEvery 200 ms; lockLifetime = 10 s via CHAOS_STUCK_MS); 8 jobs of 4 s;
worker A (concurrency 2) starts, worker B starts 1 s later. No kill/pause/restart.
| lockLimit | trials | jobs completed twice |
|---|---|---|
| default (0) | 3 | 2/8 in every trial |
| = concurrency (2) | 2 | 0/8 |

Timeline (trial 3, ag-A.out / ag-B.out here; seconds since enqueue):
jobs 4,5: START 8.2 A, END 12.2 A, START 12.2 A, END 16.3 A  (worker B ran nothing; A locked all 8 at ~0.2 s)
jobs 6,7: START 16.3 A, END 20.3 A (once)

Reading (to confirm in source): with lockLimit 0 a worker locks all runnable jobs; queued jobs wait in its local
queue with the lockedAt from the lock scan. Jobs 4,5 start at 8.2 s with an 8 s-old lock; starting a job does not
refresh lockedAt and the first renewal comes lockLifetime/2 later, so their lock expires (~10.2 s) while they run.
The expired-lock recovery scan re-locks the running jobs and queues them again -> each completes twice. With another
worker winning the re-lock, the two runs would overlap. The `isExpired()` guard before running only checks the
local copy before start, so it cannot catch expiry during the gap. Related closed (unverified) issue: agenda#1413
("Issue with jobs that expire before they started running", closed 2026-01 in the 6.x migration: "open a new issue
if still relevant"). Default lockLifetime is 10 min, so any job that waits close to 10 min in a backlog is exposed.
