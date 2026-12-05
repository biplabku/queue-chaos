# D12b candidate list (frozen 2026-12-05, before any replay run)

**FROZEN 2026-12-05 12:14 before any replay run. Do not edit rows; record outcomes in D12b-results.md.**

Rule: BUGS.md, section "D12b extension corpus" (fixed 2026-12-05). Already in D12 (#1-6) are not repeated.
Search terms: lost, duplicate, twice, stuck, stalled, never, orphan, concurrent (issue/PR search, state closed, closed >= 2023-01-01);
release notes / CHANGELOG grep: lost, duplicat, twice, stuck, stall, never, orphan, reconnect, restart, shutdown, lock, heartbeat, rescue, ack, requeue, concurrent.
Repos searched (21): taskforcesh/bullmq, graphile/worker, timgit/pg-boss, agenda/agenda, celery/celery, celery/kombu, rq/rq, python-arq/arq, Bogdanp/dramatiq, coleifer/huey, sidekiq/sidekiq (Changes.md; no GitHub releases, tags only), resque/resque, bensheldon/good_job, rails/solid_queue, contribsys/faktory, hibiken/asynq, riverqueue/river, oban-bg/oban (CHANGELOG.md; some tags have no GitHub release object), apalis-dev/apalis, apalis-dev/apalis-redis, apalis-dev/apalis-postgres.
Counts: screened 1345 issues/PRs from search + 2027 release-note lines matching the grep terms (all titles/lines skimmed, ~110 looked at in detail).
Included 24, excluded 28 listed below (the rest were questions, docs, UI, typing, or non-delivery bugs and are not listed).
Version check: "contains" = `gh api compare <merge sha>...<tag>` is ahead (fix in tag) and buggy tag is behind (fix not in tag). Exception noted per row.
Caveats: (a) rows needing a non-default feature (concurrency limits, localQueue, two capsules, async supervisor) are flagged "feature" and may become "could not build" in the report. (b) Issue numbers are given where the fix PR links an issue; otherwise the PR is cited.

## Included
| # | repo | issue / PR | symptom | buggy -> fixed (verified) | trigger | expected |
|---|---|---|---|---|---|---|
| 1 | graphile/worker | #621 / PR #622 https://github.com/graphile/worker/issues/621 | localQueue batch fetch locks several jobs of one named queue, which run concurrently (feature: localQueue) | v0.17.3 -> v0.18.0 | load | concurrent |
| 2 | agenda/agenda | #1778 / PR #1782 https://github.com/agenda/agenda/issues/1778 | stop() unlocks a still-running job, another instance runs it too | agenda@6.2.5 -> agenda@6.2.6 | term | concurrent |
| 3 | agenda/agenda | #1749 / PR #1750 https://github.com/agenda/agenda/issues/1749 | recurring job left locked by a crashed worker can be starved forever (6.2.6 note: release lock when job's nextRunAt too far ahead) | agenda@6.2.5 -> agenda@6.2.6 | kill | stuck |
| 4 | agenda/agenda | #1817 / PR #1819 https://github.com/agenda/agenda/issues/1817 | drain() leaves prefetched jobs locked, stop() cannot release them | agenda@6.2.7 -> agenda@6.2.8 | term | stuck |
| 5 | rails/solid_queue | #748 / PR #768 https://github.com/rails/solid_queue/issues/748 | ClaimedExecution stuck in claimed forever when #finished raises (DB error) | v1.7.0 -> v1.7.1 | broker-restart | stuck |
| 6 | rails/solid_queue | #755 / PR #770 https://github.com/rails/solid_queue/issues/755 | TERM received during supervisor boot is lost; forked worker keeps claiming jobs until SIGKILL | v1.6.0 -> v1.7.0 | term | stuck |
| 7 | rails/solid_queue | PR #761 https://github.com/rails/solid_queue/pull/761 | concurrency lock leaks cause duplicate job execution (feature: limits_concurrency) | v1.4.0 -> v1.5.0 | kill | dup |
| 8 | rails/solid_queue | #546 / PR #547 https://github.com/rails/solid_queue/issues/546 | worker dies, concurrency limit not reset, blocked jobs never run (feature: limits_concurrency) | v1.1.4 -> v1.1.5 | kill | stuck |
| 9 | rails/solid_queue | #827 / PR #831 https://github.com/rails/solid_queue/issues/827 | job outliving its concurrency lock releases the lock of its replacement, two run at once (feature) | v1.7.1 -> v1.7.2 | pause | concurrent |
| 10 | rails/solid_queue | PR #815 https://github.com/rails/solid_queue/pull/815 | async supervisor: in-flight jobs not released when shutdown times out (feature: async mode) | v1.7.0 -> v1.7.1 | term | lost |
| 11 | rails/solid_queue | PR #712 https://github.com/rails/solid_queue/pull/712 | race between job enqueue and concurrency unblock (feature: limits_concurrency) | v1.3.1 -> v1.3.2 | load | stuck |
| 12 | bensheldon/good_job | #1843 / PR #1844 https://github.com/bensheldon/good_job/issues/1843 | perform_limit: 1 lets two same-key jobs run at once (feature: concurrency) | v4.20.0 -> v4.21.0 | load | concurrent |
| 13 | resque/resque | #1883 / PR #1967 https://github.com/resque/resque/pull/1967 | heartbeat thread dies on a transient Redis error, worker looks dead and is pruned | v3.0.0 -> v3.1.0 | broker-restart | stuck |
| 14 | timgit/pg-boss | PR #953 (issue #951) https://github.com/timgit/pg-boss/issues/951 | new handler registered after stop() begins during a pending job claim | 12.36.0 -> 12.37.0 | term | lost |
| 15 | rq/rq | #2533 / PR #2535 https://github.com/rq/rq/issues/2533 | idle worker with --with-scheduler gets BLPOP reply after SIGTERM, job in no queue/registry (feature: --with-scheduler) | v2.12 -> v3.0 | term | lost |
| 16 | celery/kombu | PR #2767 https://github.com/celery/kombu/pull/2767 | redis: unacked message dropped when restore hits a connection error | v5.6.2 -> v5.7.0 | partition | lost |
| 17 | celery/kombu | #2756 / PR #2757 https://github.com/celery/kombu/issues/2756 | redis: worker never detects a silently dropped BRPOP connection, never consumes again | v5.6.2 -> v5.7.0 | partition | stuck |
| 18 | celery/celery | PR #10345 https://github.com/celery/celery/pull/10345 | Consumer.on_close() clears reserved_requests on every broker reconnect, concurrency limiter lost | v5.6.3 -> v5.7.0 | broker-restart | concurrent |
| 19 | celery/celery | PR #10151 (fixes #10096) https://github.com/celery/celery/pull/10151 | worker fails to reconnect after redis failover. v5.6.3 contains it per release notes; compare says diverged (backport) | v5.6.2 -> v5.6.3 | broker-restart | stuck |
| 20 | python-arq/arq | PR #370 https://github.com/python-arq/arq/pull/370 | worker stuck in terminating state (merged 2022-12-06, released in v0.26.0 on 2024-05-01) | v0.25.0 -> v0.26.0 | term | stuck |
| 21 | apalis-dev/apalis | PR #492 https://github.com/apalis-dev/apalis/pull/492 | redis restart permanently breaks fetch_next, no keep_alive | v0.6.3 -> v0.6.4 | broker-restart | stuck |
| 22 | oban-bg/oban | CHANGELOG v2.24.1 "Prevent newer execution from overwriting" (no issue number) https://github.com/oban-bg/oban/blob/main/CHANGELOG.md | ack from an old executor moves a job out of completed (error/snooze) | v2.24.0 -> v2.24.1 | pause | dup |
| 23 | oban-bg/oban | #1499 https://github.com/oban-bg/oban/issues/1499 (mapped to CHANGELOG v2.24.1 "Track notify listeners in isolated registry", mapping by date, not by link) | queue producers do not resubscribe after the Postgres notifier crashed and restarted | v2.24.0 -> v2.24.1 | broker-restart | stuck |
| 24 | sidekiq/sidekiq | #6379 (Changes.md 8.1.3) https://github.com/sidekiq/sidekiq/issues/6379 | two capsules on one queue: long jobs run in parallel during shutdown (feature: 2 capsules) | v8.1.2 -> v8.1.3 (git tags) | term | concurrent |

## Excluded
| issue | reason |
|---|---|
| bullmq #4585/#4586, #4479; river JobRescuer #1302 | already in D12 (#1, #2, #3) |
| bullmq #3971 / #4947 (resume after pause(true) stuck) | trigger is an API call, not a harness fault |
| bullmq PR #4589 / #4587 (stalled key mismatch, v6.2.1) | issue titled Elixir; Node impact unverified |
| bullmq #4311 dedup keys, flow fixes | already rejected in D12 (dedup/flows) |
| bullmq #4151, #4186 (cluster) | cluster only |
| celery #11079, #11086, #11037, #11036, #11089 and other Nov 2026 issues | closed after v5.7.0 (2026-11-05), no release has the fix |
| celery #10803 (gevent), #11059 | gevent pool, not default pool |
| celery #10957 (stall on result backend failure) | result-backend fault, not broker; low harness value |
| kombu #2815, #2804, #2840, #2841, #2829 | closed after v5.7.0 (2026-11-03), unreleased |
| kombu #2593 (consumer recovers after restart) | kombu-level consume() API, not worker path |
| kombu #2762, #2775 | CPU busy-loop, not delivery |
| rq #2496 (PR #2501) | fix PR not merged |
| rq #2620, #2539 | fix not in a release (v3.0.1 is latest, 2026-11-28) or not delivery |
| rq abandoned jobs #2289/#2290 | already rejected in D12 (work-horse limit) |
| pg-boss #914 | multi-instance cron with cronMonitorIntervalSeconds, cron not used |
| pg-boss #925 | already rejected in D12 |
| pg-boss #976, #942, #1023 | groupConcurrency / upsert features not used |
| pg-boss #850 (LISTEN reconnect) | latency only (polling fallback) |
| graphile #541 (LISTEN drops), #560 | polling fallback; fix in v0.17.3 era but latency only |
| graphile #592 | pool state bug after seppuku, no fix release found |
| agenda #1710 (agenda.now repeated, mongo-backend 4.0.3) | needs removeOnComplete=false; not a delivery path of the adapter, no core version |
| agenda #1764 (notification reconnect backoff) | CPU/retry loop only |
| solid_queue #821 | needs failing jobs with huge error on MySQL |
| solid_queue #735 (PR #771) | no release tag contains it by release-note grep |
| solid_queue #725, #650 | no linked fix PR found |
| good_job #1590, #989, #1669 | no linked fix PR/release found |
| river #1579, #1358, #1602 | notifier/cancel-notification loss or leader election; D12 rejected the notifier class, #1602 has no fix release |
| oban #1519 (concurrent staging) | closed 2026-10-19, after v2.24.2 (2026-10-14), no release |
| oban #1488, #1141, #1301 | cron/leader (Pro peers), or no fix PR |
| oban #1497 / v2.24.2 pkill release fix | issue closed 2026-09-02 but note is under v2.24.2 (2026-10-14); version mapping unclear |
| sidekiq #7129 (shutdown -t < 3 s loses job) | "fix" is refusing to start, issue still open |
| sidekiq #7117, #7086 | no fix in Changes.md up to 8.1.8 |
| dramatiq #850 (PR #857), #708 (PR #709), #605 | ordering change / pipelines / retry feature, not delivery on default path |
| huey (3.3-3.5 notes) | no delivery bug with buggy release found (chords, stats, shutdown hang only); #915 has no fix PR |
| faktory, asynq (#979 v0.25.1) | no fix-with-release delivery bug found; asynq #979 server state only |
| apalis-redis #76, #108; apalis #673; apalis-redis PR #121 | fix release unclear, DAG feature, or retry-policy only |
