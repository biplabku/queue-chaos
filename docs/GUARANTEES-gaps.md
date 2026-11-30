# Gaps behind GUARANTEES.md

## Untested or thin cells (updated 2026-11-29 after D10 + full poison run)

- Not run as a separate fault: graceful term for bullmq, celery default, apalis-redis, apalis-pg; agenda has only
  poison runs and the lockLimit repro (experiments/agenda-locklimit/NOTES.md); disk full only for the Postgres queues
  (Redis, Mongo and Faktory queues not tested; 80% duty is extreme, realistic duty only for oban and solid_queue).
- Seeds: d10 cells are 3 seeds (term 2 per grace value); poison 3 seeds, crash variant only (no raise).
- bullmq, celery, apalis cells come from the v0.3/v0.5 tables in FINDINGS.md (different workload sizes, pre-fix
  checker for some; BullMQ version not recorded).
- Triage complete (2026-11-29): no [untriaged] cells left. Checker limitations found while triaging, to fix in a
  later checker version (results are never pooled across versions): (1) a run with no END counts as alive until its
  worker's EXIT is logged, so a redelivery that starts just before the EXIT is flagged concurrent (celery reliable term);
  (2) broker events explain a duplicate only at their timestamps, so two runs inside one disk-full window
  show as dup_unexplained (pg-boss, good_job). Drain must exceed each
  queue's recovery interval (kombu restore sweep ~100 s; celery default restart looked lossy at 60 s).
- apalis harsh-mix runs (4 s long jobs, 6 s orphan timeout): 5 runs with 3-6 dup_unexplained and 1-3 concurrent.
  Likely apalis#832 (heartbeat stall), not separated from the mixed faults. D14 apalis term-start dups likewise.
- Design question, not a bug: apalis orphan recovery re-enqueues a crashing job with no attempt limit (crash loop).
- Mixed-fault good_job runs (results-harsh/good_job) were in development mode; do not cite them.

## Candidate upstream doc PRs

Only where the measured behaviour is not clearly stated in the docs we looked at; check each project's current docs
and issues before filing.

1. **kombu/Celery: restore sweep period.** `acks_late` + `reject_on_worker_lost` redelivers a killed task about
   90-100 s later whatever `visibility_timeout` is set to (sweep every 10th 10 s tick). Related: kombu PR #2755
   (docs on restore sweeps), celery#4976. Evidence: `FINDINGS.md` v0.3 reading, `data/celery-restore-delay-2026-11-26.tar.gz`.
2. **Celery/kombu: Redis partition loss in reliable mode.** In-flight BRPOP can pop a message whose reply is lost, and
   the `unacked` write never runs (3 jobs per run). Docs say reliable mode avoids loss on worker failure without
   mentioning network faults. Evidence: `FINDINGS.md` kombu PR #2831 table, `data/kombu-pr2831-partition-ab-2026-11-27.tar.gz`.
3. **GoodJob: advisory-lock loss on DB reconnect.** In production mode the default advisory strategy re-runs 4/4
   running jobs after one Postgres restart; skiplocked/hybrid only in development mode. Reported as context in
   good_job#1927 (our PR #1928 closed). Wait for the maintainer before any doc PR.
4. **Solid Queue: finalize failure releases running claims (async mode).** Docs do not say a failed finalize (DB restart
   or disk full) can lead to concurrent re-runs. Evidence: `repros/solidqueue-async-release/README.md`,
   `results-restart/summary.txt`, `results-resource/summary.txt`; ties to upstream #842.
5. **apalis (redis and postgres): worker exits on transient broker errors.** README setup returns `Err` on a short
   restart; docs do not show a supervision pattern. Evidence: `repros/apalis-redis-restart/`, `repros/apalis-postgres-restart/`,
   `results-resource/summary.txt` (77 exits on disk full); related apalis-dev/apalis-redis#127.
6. **Agenda: default `lockLimit` 0 and lockLifetime.** Jobs waiting in a worker's local queue can have their lock expire
   before they start, completing twice with no fault (2/8 jobs, 3/3 trials). Filed as agenda#1824; a docs note on
   `lockLimit` is the smaller change. Evidence: `experiments/agenda-locklimit/NOTES.md`.
7. **Sidekiq: short `-t` shutdown.** Done: fixed upstream by sidekiq#7130 (merged 2026-11-29). No doc PR needed.
8. **Graphile Worker: 4 h lock after a crash.** Documented. Related new bugs filed: graphile/worker#662 (restart),
   #663 (shutdown-aborted jobs stay locked).
9. **Dramatiq: stranded ack set after Redis restart.** Filed as dramatiq#925 (all defaults 2/30 runs).
