# GoodJob 4.24.1: jobs run twice concurrently after a Postgres restart

`run.sh`: Postgres 16 in Docker, 2 GoodJob worker processes (4 threads each, adapters/good_job app), 4 jobs of 8 s,
`docker restart` of Postgres while the jobs run, then count STARTs per job.

| Lock strategy | Trials | Jobs started twice (overlapping the first run) |
|---|---|---|
| advisory (default) | 3 | 4/4 in every trial |
| skiplocked | 1 | 4/4 |
| hybrid | 1 | 4/4 |
| advisory, no restart (control) | 1 | 0/4 |
| advisory, 1 worker process (8 threads) | 1 | 0/4 |
| skiplocked + patched `Process.inactive` | 3 | 0/4 in every trial |
| hybrid + patched `Process.inactive` | 1 | 0/4 |
| advisory + patched `Process.inactive` | 1 | 4/4 (job advisory locks are lost too) |

Patch (adapters/good_job/app.rb, only with GJ_PATCH_INACTIVE=1): a process counts as inactive only if its advisory
lock is gone AND updated_at < EXPIRED_INTERVAL.ago.

The first run keeps going and finishes; the second run starts 0.2–1.2 s after Postgres is back, on either process.
Needs at least 2 processes (single process: no double run).

Cause (confirmed for skiplocked/hybrid by the patch below): `GoodJob::Process.inactive` (app/models/good_job/process.rb:66-70)
treats a process with `lock_type: advisory` as dead as soon as its session advisory lock is gone. A Postgres restart
drops every session's advisory locks, so the next `Process.cleanup` sees all live processes as inactive, calls
`Job.release_process` (clears locked_by_id) and deletes their records; their running jobs become claimable. With the
default advisory job lock strategy the jobs' own advisory locks are also gone. Process records use lock_type 0
(advisory) even when lock_strategy is skiplocked/hybrid, which is why those strategies are affected too.
Possible fix: treat a process as inactive only if its advisory lock is gone AND its heartbeat (updated_at) is older
than EXPIRED_INTERVAL; live processes re-take their lock / refresh on reconnect.
