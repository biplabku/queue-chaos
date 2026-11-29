# Feature research (2026-11-28/29). All issue numbers verified via gh. Doc quotes fetched live.

## A. GoodJob 4.24.1: second worker starts same job after Postgres restart

Verdict: PARTLY DOCUMENTED, but this exact scenario (concurrent execution while original continues) is APPARENTLY UNREPORTED.

Docs:
- Claim: "GoodJob guarantees that a completely-performed job will run once and only once."
  https://github.com/bensheldon/good_job#exceptions-retries-and-reliability (README "Exceptions, retries, and reliability")
  Contradicted for our case: the original process completes the job AND a second worker runs it.
- Closest at-least-once admission (README "Interrupts, graceful shutdown, and SIGKILL"): "The job can then be recovered as an interrupted execution, which may run it again; external effects should be idempotent." Applies only to :skiplocked/:hybrid cleanup failure and to dead processes (SIGKILL/power loss), not to a live process that lost its DB session.
- PgBouncer: "GoodJob is not compatible with PgBouncer in transaction mode ... GoodJob uses connection-based advisory locks and LISTEN/NOTIFY, both of which require full database connections." (README, PgBouncer section)
- Also: "`:advisory` and `:skiplocked` workers must not run at the same time, because neither sees the other's locks and the same job may be performed twice."
- No README sentence says a DB restart or connection loss can cause concurrent re-execution.

Issues/PRs (bensheldon/good_job):
- #1599 closed 2025 "Same job performed by all threads": cause was Neon PgBouncer transaction pooling. Maintainer: "That means the job isn't being locked correctly ... GoodJob requires a true Postgres database connection for the lifetime of the job." Fixed by config. Same root mechanism (lock not held by a stable session), different trigger.
- #1573 open 2025 PgBouncer transaction mode. Maintainer: "GoodJob (currently) uses connection-based advisory locks to lock jobs. Moving off of that is planned, but timeline is indeterminate."
- #985 open 2023 "Revisiting SKIP LOCKED / advisory locks": maintainer names "stale locks and heartbeats" as the elephant in the room.
- #296 closed 2021 "Handle database connection drops" and #303 closed 2021 "Unsubscribed LISTEN forever after database connection lost": notifier reconnect only, nothing about job locks.
- #1446 open 2024 RecordAlreadyAdvisoryLockedError with multi-node cron (unrelated, cron).
- PR #1887 merged 2026-10-27 "Release abandoned job claims after database failures": skiplocked/hybrid claim cleanup; retries release every 5 s on connection failure. Direction is toward :skiplocked/:hybrid, which writes the claim to the row (not session-bound).
- No issue found for: DB restart / failover / advisory lock loss causing double execution (searched: connection lost, lock lost, restart postgres, failover, reconnect, executed twice, heartbeat, stale lock).

Original worker on connection drop: I did NOT read source (task said gh/web only, low tokens). Docs/issues show no lock-loss detection or job abort; README says the job completes with the session-bound lock gone. Needs source confirmation in lib/good_job/job_performer + advisory_lockable before filing (check whether lock is re-acquired/validated on the reconnected connection, and whether `advisory_lock_heartbeat` matters).
Suggested next step: file as new issue with harness repro; mention :hybrid/:skiplocked as the proposed mitigation and test whether it also double-runs.

## B. Per queue + feature

Doc quote caveat: the Oban Cron guarantee is quoted via issue #1488 (which cites the Periodic Jobs guide) because the HexDocs fetch returned no usable text.

### Scheduled / periodic
- Oban Cron. Guarantee: cron entries inserted once per schedule (leader-only; unique protects). Cited in https://github.com/oban-bg/oban/issues/1488
  - #1488 closed 2026 Peers.Database holds stale leadership indefinitely -> cron inserts every entry twice (Notifiers.Postgres behind pooler). Fixed (closed 2026-07-31).
  - #1494 closed 2026 Cron plugin logger crash when DB unavailable. Fixed.
  - #1499 closed 2026 producers don't resubscribe after Postgres notifier crash/restart. Fixed.
- River periodic. Doc (per River Pro text quoted in #1602 thread): "Regular periodic jobs in River are prone to being duplicated, though one can use unique jobs to protect against this." https://riverqueue.com/docs/periodic-jobs
  - #1602 closed 2026-11-14 Two leaders after PG crash (river_leader UNLOGGED) -> periodic job runs twice. Found by external autonomous fault tool "hydo" (kakoc/hydo): prior art/competition for this kind of finding. Fixed.
  - #1576 closed 2026 PeriodicJobEnqueuer error on stop during leader start. #742 open leader in multi-service.
- GoodJob cron. Doc: cron_graceful_restart_period "should match the expected downtime during deploys. Like enabling cron on multiple processes, this relies on cron-created job records being preserved to avoid re-enqueuing" (README).
  - #731 closed 2022 cron race across processes (advisory lock contention). #1446 open 2024 multi-node cron log noise; maintainer: unique-constraint errors are "how GoodJob prevents cron" dupes. #1520 open 2024 "Cron start problem". Dedup relies on unique index (scheduled_at,cron_key) so duplicates unlikely; missed runs during downtime are the weaker side (graceful_restart window).
- Solid Queue recurring. #823 closed 2026 AsyncSupervisor stops permanently after transient DB outage; #792 closed 2026 dynamic reschedule not detected on same-key recreate; #838 open 2026 Puma async mode jobs go back to queue on stop. No dup-run issue found by search (not exhaustive).
- BullMQ job schedulers. Doc: upsertJobScheduler is the idempotent way to define schedules. https://docs.bullmq.io/guide/job-schedulers
  - #3063 open 2025 remove+upsert in close succession creates no new delayed job (missed runs forever). #3037 open 2025 repeatable stuck with past timestamp. #5190 open 2026 `every` scheduler emits job after endDate. #5238 open 2026 drain() drops waiting scheduler job. #635 open 2021 missing lock errors on repeatable.
- Agenda repeatEvery. Doc: README "Multiple job processors" (lock-based, defaultLockLifetime).
  - #1778 closed 2026-07-20 stop() unlocks still-running job -> duplicate concurrent execution across instances. Fixed. #724 closed 2018-era "Job running multiple times on restart" (closed 2026). #535 closed 2017 unique() doesn't guarantee uniqueness.
- pg-boss schedule. Doc: https://timgit.github.io/pg-boss/ (SKIP LOCKED, "reliable asynchronous execution"; no explicit cron once-guarantee quote found).
  - #945 closed 2026 schedule() persists db option wrongly. #925 closed 2026 stale worker's complete() settles newer attempt after heartbeat claim lost (partition). #942 closed 2026 concurrent upsert() leaves duplicate queued jobs for same singletonKey. Fixed.
- Celery beat. Doc: "...at a time, otherwise you'd end up with duplicate tasks" (only run one beat) https://docs.celeryq.dev/en/stable/userguide/periodic-tasks.html . #7148 open 2021 "beat should be stateless"; #6313 open 2020. No built-in leader election: by design, documented.

### Unique / dedup
- BullMQ deduplication. Doc: "While this job is not moved to completed or failed state, next jobs added with same deduplication id will be ignored" https://docs.bullmq.io/guide/jobs/deduplication
  - #5154 open 2026 (Pro) deleteGroups leaves dedup keys -> later adds silently dropped. #3168 open 2025. Stuck dedup key after worker kill is an untested area.
- Oban unique: job.ex `unique: [period:, states:, ...]`. Fetch of guarantee text failed; no past issue found (search rate-limited, not exhaustive). Known design: check-then-insert with advisory lock.
- River unique. https://riverqueue.com/docs/unique-jobs ("repeated insertion ... returns the existing job"). #1183 open 2026 UniqueOpts without JobStateRunning. Unique uses unique index on states bitmask; state transitions (retry/discard) can reopen the slot, a property to test.
- GoodJob concurrency controls. Doc: "Limiting concurrency can help prevent duplicate, double or unnecessary jobs from being enqueued, or race conditions when performing" (README). #1335 closed 2024 perform_now with concurrency can run twice; #1693 open 2025 bulk enqueue incompatible with concurrency; #1278 open 2024 retry scheduling imprecise. Perform-time limit uses advisory locks (same session-loss exposure as Part A).
- Solid Queue concurrency controls. Doc: "limits_concurrency ... duration: max_interval_to_guarantee_concurrency_limit" (README): the limit is only guaranteed up to `duration`. https://github.com/rails/solid_queue#concurrency-controls
  - #735 closed 2026-08-29 limits_concurrency bypassed after non-graceful shutdown (concurrent runs after force kill). #546 closed 2025 worker dies, limit not reset. #538 closed 2025 prevent duplicate enqueue. #531 closed 2025 deadlock. Fixed, but semaphore expiry vs long jobs remains by design.
- asynq Unique. Doc: wiki https://github.com/hibiken/asynq/wiki/Unique-Tasks (TTL-based lock). #1162 open 2026 Unique(TTL<1s) creates permanent lock (int truncation). #554, #886, #1050 open feature requests. Lock is TTL, not tied to task lifecycle: job running longer than TTL allows a duplicate (by design); crash leaves lock until TTL.

## Ranking: top 5 fault-injection targets

1. Solid Queue concurrency controls (limits_concurrency) + SIGTERM-with-deadline / kill -9 / long job > duration. Why: #735 and #546 just fixed, recent churn, semaphore expiry is time based. Property: with `limits_concurrency to: 1`, max concurrent executions of same key is never > 1 across 3 workers through kill, deadline-SIGTERM, and a job longer than `duration`; and after worker death every blocked job eventually runs exactly once.
2. GoodJob cron + concurrency controls under Postgres restart / failover (ties to Part A). Why: advisory-lock-based perform-time limits share the session-loss flaw; unreported. Property: with total_limit/perform_limit 1, no two executions of same key overlap in wall time across a DB restart; each cron tick (cron_key,scheduled_at) enqueued and run exactly once across 3 nodes.
3. BullMQ job schedulers with Redis restart / kill worker / multiple workers. Why: many open scheduler bugs (#3063, #3037, #5190, #5238), Redis failover loses data windows. Property: an `every: 1000` scheduler yields one job per tick (no gaps, no duplicates) across 3 workers through Redis restart, SIGKILL, and upsert/remove cycles; no job after endDate.
4. Oban unique + Cron after leader loss (pooler/partition/pause). Why: #1488 and River #1602 both fixed stale-leader duplicates in 2026, suggesting sibling paths (Peers.Postgres, Notifier reconnect #1499) remain. Property: each cron tick runs exactly once across 3 nodes through pg restart, SIGSTOP of leader for > leader TTL then SIGCONT, and network partition; unique job with `period` never has two rows in unique states.
5. pg-boss schedule + singletonKey/heartbeat under network partition. Why: three fresh 2026 bug fixes (#925, #942, #945) in the same area; heartbeat-claim-loss behaviour similar to Part A. Property: each cron tick (schedule key + slot) yields exactly one job across 3 nodes; a stale worker whose claim was lost never completes a newer attempt; at most one active job per singletonKey.
Runner-ups: Agenda repeatEvery/stop (fixed #1778, likely siblings), asynq Unique TTL vs long task (#1162), River unique state reopen (#1183).
Note: hydo (kakoc/hydo) already files fault-injection bugs on River and Oban; prefer targets it has not hit (GoodJob, Solid Queue, BullMQ, pg-boss).
