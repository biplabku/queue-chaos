# Issue mining: open delivery-correctness issues (2026-11-28)

Method: `gh issue list -R <repo> --search ... --state open`, then `gh issue view` on promising hits. All numbers verified via gh. Titles truncated. "Maint" = a maintainer/collaborator/member commented. No issue was reproduced by us; symptoms are as reported.
Gaps: no promising open hits found for pg-boss, huey, oban (repo oban-bg/oban), resque (only #1047 from 2013), que, faktory. Only first-page search results (5-6 per term) were scanned, so coverage is partial.
Note: several fresh issues (rq#2495, procrastinate#1633, celery#10954) were filed by `aviadr1` and say they were written by an AI. Someone else is doing similar work; expect overlap and check for duplicates before filing.

## Candidates

### celery/celery
- #9882 "Celery Task Duplication with Valkey 8.0.1" (open, 2025-09) - one task id delivered 35+ times; acks_late, gevent, long ETAs, Redis-protocol broker. Maint (auvipy) replied. Fault: SIGKILL/SIGSTOP worker + visibility_timeout shorter than ETA; broker restart.
- #5935 "Long running jobs redelivering after broker visibility timeout" (open, 2020, 40 comments) - acks_late long task redelivered every visibility_timeout, concurrent execution. Maint replied. Fault: SIGSTOP / long job > visibility_timeout (checker: concurrent execution).
- #10954 "A pool child lost after a task's link is published, before its result is stored, fires the..." (open, 2026-10) - pool child SIGKILL between link publish and result store -> link fires/duplicates. Maint replied, repro included (Celery+Redis). Fault: SIGKILL pool child at random.
- #11038 "Chord stays PENDING forever when a pool process is lost after a header stored SUCCESS" (open, 2026-11) - stuck chord, Redis backend, repro with random child SIGKILL every ~2s. Maint replied. Fault: SIGKILL child (checker: stuck).
- #4976 "Worker restarted and visibility timeout not exceeded - task will not be re-executed" (open, 2018) - message invisible until timeout after restart. Fault: SIGKILL worker.
- #6236 "ETA tasks restored before visibility timeout reached" (open, 2020). Fault: worker restart with ETA load.
- celery/kombu #337 "Redis transport causes multiple Celery job runs if eta exceeds visibility timeout" (open, 2014, 33 comments); kombu #758 "SQS Messages not being ack'd/deleted" (2017). Not harness-relevant for SQS.

### sidekiq/sidekiq
- No new open delivery bugs found beyond #7129 (ours). Basic fetch loses in-flight jobs on SIGKILL by design (Pro super_fetch addresses it).

### taskforcesh/bullmq
- #5241 "Worker on Redis Cluster stops fetching jobs for good after a blocking-connection wa..." (open, 2026-11-27, 0 comments) - idle worker on ioredis Cluster (3m+3r, k8s) stalls forever while process healthy. Fault: Toxiproxy partition/latency to a cluster node, or node failover (planned cluster failover).
- #5225 "Worker on an ioredis Cluster stops for good after one 'None of startup nodes is available'" (open, 2026-11-24, 0 comments) - blocking conn stuck in `end`. Fault: partition all cluster nodes briefly.
- #4138 "Worker bclient never recovers when underlying ioredis Cluster duplicate gets wedged" (open, 2026-04, 6 comments). Same family.
- #4912 "Worker.close() can hang on a Cluster connection" (open, 2026-10). Fault: partition + SIGTERM grace.
- #5220 "Worker hot-loops and freezes the process when its connection has enableOfflineQueue: false" (open, 2026-11).
- #2151 "Repeatable job is not picked up if Redis is reconnected" (open, 2023, 9 comments). Fault: broker restart (stuck/lost schedule).
- #1253 "Sentinel failover or redis reconnect will cause defined commands to fail" (open, 2022, 0 comments; refs ioredis#1081). Fault: Redis restart/failover (script cache lost).
- #3298 "waitUntilFinished() got stuck..." (open, 2025, 10 comments).
- #5183 PG backend: QueueEvents can miss events under concurrent workers (open, 2026-11-20) - PG backend, new.

### rq/rq
- #2338 "RQ scheduler can sometimes duplicate jobs" (open, 2025-11, 5 comments) - multiple scheduler instances, lock expiry race -> duplicate enqueues. Maint (selwin) replied. Fault: many workers w/ scheduler, SIGSTOP the lock holder (leader/split-brain style).
- #2495 "A worker whose lease expired can still settle a job that another worker has taken" (open, 2026-09, AI-written) - concurrent execution + wrong FINISHED. No maint reply yet. Fault: SIGSTOP worker past lease, resume.
- #2610 "Intermediate queue cleanup re-runs or fails jobs because the first_seen key outlives the job" (open, 2026-11-27, 0 comments) - retried stuck job runs twice. Fault: SIGKILL worker between BRPOPLPUSH and start, repeat.
- #381 "Making RQ reliable (not lose any jobs)" (open, 2014) - historic.

### python-arq/arq
- #482 "Race condition with retries and multiple workers" (open, 2024-10, 1 comment) - jobs run sooner than scheduled; reporter could not repro; goes away with 1 worker. Fault: many workers + Retry jobs + SIGSTOP.
- #402 "Lost job is retried after WORST job timeout, not ITS timeout" (open, 2023). Fault: SIGKILL worker (stuck-time measurement).

### riverqueue/river
- #1258 "River job stuck at running" (open, 2026-05, 7 comments, brandur engaged) - ~5000 jobs stuck running despite rescuer. Fault: SIGKILL workers, Postgres restart.
- #1225 "river stuck connected to read-only postgres instance" (open, 2026-04, 14 comments, maintainers engaged) - after RDS failover, client stays on read-only node. Fault: Postgres primary failover (planned) / pg_promote with pooled conns.
- #1105 "Worker is trying to rescue jobs from queues that are not assigned to it" (open, 2025-12, 12 comments) - rescuer reclaims other queues' jobs -> duplicate runs. Fault: many workers with different queue sets + SIGSTOP.
- #742 "River leader in multi-service ecosystem" (open, 2025-02).

### bensheldon/good_job
- #1249 "Jobs that raise exceptions sometimes stay stuck as Running" (open, 2024, 1 comment). Fault: Postgres restart / connection drop.
- #1520 "Cron start problem" (open, 2024, 21 comments) - cron may not fire/duplicate. Fault: many workers + SIGSTOP (cron leader).
- #1446 Unhandled RecordAlreadyAdvisoryLockedError (open, 2024).

### rails/solid_queue
- #808 "A heartbeat that blocks forever is never detected, unlike one that fails" (open, 2026-09, 3 comments, maintainer rosa replied) - hung heartbeat -> process never pruned, jobs claimed stay stuck. Fault: SIGSTOP / DB network partition.

### Bogdanp/dramatiq
- #431 "Delayed messages are being duplicated on work queue..." (open, 2021, 6 comments, no maintainer) - gevent, two instances. Fault: many workers.
- #692 "Message Re-queued without worker failure or code error during long running task" (open, 2025-04). Fault: CPU-starved job (heartbeat starvation) / SIGSTOP.
- #899 "A second SIGTERM leaves the worker process running when a non-daemon thread..." (open, 2026-09). Fault: SIGTERM x2 with grace.

### hibiken/asynq
- #1144 "Orphaned Tasks Stuck in ACTIVE State Without Lease Data" (open, 2026-06, 0 comments) - ACTIVE with no lease -> never recovered. Fault: SIGKILL worker / Redis restart without persistence (checker: stuck).
- #1190 "Syncer retries always fail with 'context canceled', so a completed task runs again..." (open, 2026-11-17, 0 comments) - code-level bug: failed ack write is never retried -> duplicate completion. Fault: Toxiproxy cut Redis during ack, then restore.
- #959 "asynq can not follow the right redis master when using sentinel mode" (open, 2024-11; collaborator replied) / #854 READONLY after failover (open, 2024) / #1053 recoverer NOT FOUND (open, 2025). Fault: Sentinel failover (planned).
- #907 "task didn't get processed even after many hours of getting picked" (open, 2024, 5 comments). Fault: SIGKILL worker.
- #1013 Registering/destroying scheduled tasks with multiple replicas (open, 2025). Fault: leader-less cron under partition.

### procrastinate-org/procrastinate
- #1633 "A worker presumed stalled still finishes or retries the job after another worker has taken it" (open, 2026-09, AI-written; member ewjoachim replied) - concurrent execution/wrong status. Fault: SIGSTOP past stalled threshold with retry_stalled_jobs.
- #1518 "Jobs permanently stuck in 'doing' - two scenarios with no recovery mechanism" (open, 2026-02, 0 comments) - k8s kills. Fault: SIGKILL, SIGTERM with short grace.
- #1334 "Stuck when network connections time out" (open, 2025-02, member replied) - worker hangs after DB packet loss. Fault: Toxiproxy timeout/blackhole on Postgres.
- #1523 Worker crashes on DB connection loss during fetch loop (open, 2026-03).

### taskiq-python/taskiq
- #556 "SEVERE? Seeing tasks remaining in queue when certain settings are applied" (open, 2025-11, 11 comments, members replied) - tasks lost on worker restart with max-tasks-per-child. Fault: SIGTERM with grace / SIGKILL.
- #544 Worker does not pick up tasks after max-tasks-per-child (open, 2025-11).
- #244 Possible scheduled tasks duplication (open, 2023). Fault: multi-scheduler.

### graphile/worker, pg-boss, oban, huey, resque, que, faktory, agenda
- agenda #1824 (ours). que #254 "Worker process shutdown deadline" (open, 2019). que #130 worker crashes if DB connection is lost (2015). No other qualifying open issues surfaced.

## TOP 10 (likely real x reproducible x popularity x open/asked)
1. celery/celery#11038 - chord PENDING forever after pool child SIGKILL; repro included, maint replied. Fault: SIGKILL child. (stuck)
2. celery/celery#10954 - pool child lost after link published -> duplicated link; repro on Celery+Redis, maint replied. Fault: SIGKILL child.
3. celery/celery#9882 - 35x duplicate delivery on Valkey acks_late + long ETA; maint replied, unresolved. Fault: SIGSTOP/long ETA vs visibility_timeout, broker restart.
4. rq/rq#2338 - scheduler duplicate enqueues across instances; maint engaged. Fault: SIGSTOP lock holder / many workers (leader election).
5. rq/rq#2610 - intermediate-queue cleanup re-runs job (first_seen outlives job); 0 comments, clear mechanism. Fault: SIGKILL between pop and start.
6. hibiken/asynq#1190 - failed ack never retried (canceled ctx) -> completed task re-runs; code-level, 0 comments. Fault: Toxiproxy cut Redis at ack.
7. riverqueue/river#1225 + #1258 - stuck on read-only PG after failover; ~5000 stuck running; maintainers engaged. Fault: Postgres failover (planned), SIGKILL.
8. taskforcesh/bullmq#5241 (+#5225) - Cluster worker stops fetching forever; fresh, 0 comments, very popular lib. Fault: partition cluster nodes (planned cluster failover).
9. procrastinate#1633 - stalled-retry then old worker settles job; member replied; concurrent execution. Fault: SIGSTOP past stalled threshold. (AI-written, overlap risk)
10. rails/solid_queue#808 - hung heartbeat never detected, jobs stuck; maintainer replied. Fault: SIGSTOP / DB partition.
Near misses: rq#2495 (same family as 9, no maint reply), river#1105 (duplicate rescue), arq#482 (unreproduced race, reporter asked), asynq#1144.

## Failover support table (could acknowledged jobs be lost?)
Generic cause: Redis replication is asynchronous (writes acked by the old master can be lost on promotion; WAIT narrows but doesn't close). Postgres async streaming replication likewise loses committed txns on promotion unless synchronous_commit/sync standby: https://www.postgresql.org/docs/current/warm-standby.html
Doc links below returned HTTP 200; support claims are from memory of the docs and not re-read, so verify before citing.

| Library | HA mode | Loss risk | Doc |
|---|---|---|---|
| Sidekiq | Redis Sentinel (no Cluster) | async failover loses acked pushes; basic fetch loses in-flight on crash | https://github.com/sidekiq/sidekiq/wiki/Using-Redis |
| Celery/kombu | Redis Sentinel via transport_options master_name (no Cluster); RabbitMQ quorum queues | acked-late tasks + async promotion | https://docs.celeryq.dev/en/stable/getting-started/backends-and-brokers/redis.html |
| BullMQ | Sentinel and Cluster via ioredis | Lua state lost on async promotion; open cluster bugs #5241/#5225 | https://docs.bullmq.io/guide/connections |
| RQ | Sentinel via custom connection class (no Cluster) | async promotion | https://python-rq.org/docs/ |
| asynq | Sentinel (RedisFailoverClientOpt) and Cluster | open sentinel issues #959/#854 | https://github.com/hibiken/asynq/wiki/Redis-Cluster |
| arq | Sentinel via RedisSettings | async promotion | https://arq-docs.helpmanual.io/ |
| Dramatiq | Redis broker takes a client; no documented Sentinel/Cluster | untested | https://dramatiq.io/reference.html |
| Faktory | single server, local RocksDB (no HA in OSS) | n/a (restart, not failover) | https://github.com/contribsys/faktory/wiki |
| Postgres-based (Oban, River, GoodJob, pg-boss, graphile-worker, Procrastinate, Solid Queue, Que) | rely on PG HA (Patroni/RDS) | async standby promotion loses committed enqueues/completions; also duplicates since in-flight rows revert to pre-ack state; advisory-lock libs (GoodJob, Que, graphile) lose locks on failover | no per-library HA doc found; river#1225 is the real-world case |
