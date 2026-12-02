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

## PR verification (2026-11-29): good_job installed from the PR branch vs main (pr-verify/ adapter copy)
To rerun: `GOOD_JOB_PATH=/path/to/good_job` (checkout of the PR branch or main) before `bundle install` in `pr-verify/adapter`.

| Strategy | main | PR branch |
|---|---|---|
| skiplocked | 4/4 in 3/3 trials | 0/4 in 3/3 trials |
| hybrid | 4/4 | 0/4 |
| advisory | — | 4/4 (not addressed by the PR) |

## Production vs development, main vs #1889 (2026-11-29)
Earlier runs had RAILS_ENV unset (= development, so advisory_lock_heartbeat was on). Rerun with D=5 so all 4 jobs are
running when Postgres restarts. Cells = jobs re-run while still running, per trial (3 trials). Files out-mq-* / out-q-*.
| Strategy | main prod | main dev | #1889 prod | #1889 dev |
|---|---|---|---|---|
| skiplocked | 0,0,0 | 1,0,0 | 0,0,0 | 0,0,0 |
| hybrid | 0,0,0 | 0,0,0 | 0,0,0 | 0,0,0 |
| advisory (default) | 4,4,4 | 4,4,4 | 4,4,4 | 4,4,4 |
With D=2 (restart just before the jobs start), main dev skiplocked/hybrid gave 4/4 in 3/3 trials (out-m-*, the earlier
result); main prod skiplocked/hybrid gave 0/4. So the skiplocked/hybrid case is development-only and timing-dependent.
