# Measured delivery guarantees

What each job queue did under the faults in this repo's harness. Every cell is an observation from a small number of
runs, not a guarantee. Verdict tags: **[documented]** the behaviour is in the project's own docs or was confirmed as
by-design (reason given), **[expected]** follows from the queue's stated at-least-once semantics, **[reported]** filed
upstream by us (link), **[fixed upstream]** fixed after our report, **[known upstream]** an existing upstream issue,
**[crash loop]** collateral of a poison job that was still crash-looping at run end, **[harness]** a checker
limitation, not a queue behaviour, **[by design, undocumented]** intended behaviour that the project's docs do not state, **[untriaged]** observed, not yet looked at. Cells that start with "0 lost / 0 concurrent"
are clean for that fault in the runs listed. Raw runs behind the cells: `data/results-{d10,poison,resource,triage,historical}-2026-11-29.tar.gz`
(local paths and host name replaced; `results-*/` paths in cells refer to the unpacked archives). The poison column is from the full crash run (19 configs x 3 seeds, 300 jobs, 6 poison ids, 150 s drain).

## Method

`chaos.py` runs a producer and 3 worker processes (4 slots each, 6 x 1 for rq) against a real broker in Docker
(Redis, Postgres, Mongo or Faktory), logs START/END/CANCEL events per job, injects faults, then checks the event log.
Faults: **kill** (SIGKILL a worker process), **term** (SIGTERM with a grace period of 1 s or 5 s while long jobs
run), **pause** (SIGSTOP a worker for 15 s, longer than the 10 s lease/visibility setting), **broker restart**
(restart the broker container), **partition** (Toxiproxy black-holes consumer traffic for 5 s or 15 s), **disk full**
(Postgres data volume filled for 5-8 s, only for Postgres-backed queues) and **poison** (every 50th job kills its
own process). The checker reports **lost** (enqueued, never completed, not failed by a documented policy it knows
about), **dup_complete** (completed more than once), **concurrent** (two overlapping runs of one job) and
**lease_overlap** (an overlap explained by a worker that froze past its lease). Standard runs are 600 jobs at 20/s, 3
faults per run, 150 s drain, seeds 1-3 (`results-d10/`); Celery, BullMQ and apalis use the earlier v0.3/v0.5 matrix
in FINDINGS.md (10 seeds per cell, 3 faults, 600 jobs). A separate "harsh" campaign (`results-harsh/`, 20 seeds, 10
mixed faults in 60 s) is quoted where a fault was not run alone. Versions from the adapters' lockfiles: BullMQ 6.7.10,
Sidekiq 8.1.7, Celery 5.4.0 (redis-py 5.0.8; kombu 5.6.2 in the restore-delay analysis), RQ (redis 5.x, version not
pinned in the adapter), Dramatiq 2.2.1, Huey 3.5.4, Resque 3.2.0, arq 0.28.0, Asynq 0.26.0, Faktory 1.10.0 (worker 1.7.0),
Agenda 6.2.8, apalis 1.2.0 (redis and postgres), River 0.51.2, Oban 2.24.2, pg-boss 12.40.0, GoodJob 4.24.1,
Solid Queue 1.7.2 (async supervisor), Graphile Worker 0.18.0. Aggregation script output is reproducible with
`matrix.py` over each `summary.txt` (kept outside the repo). Disclosed non-default settings are in FINDINGS.md
("Disclosures for the new adapters"), for example Dramatiq `maintenance_chance=1e6` and 1 s retry delays.

## Matrix

Run counts are in parentheses; "n/t" = not tested as a separate fault (see the gaps file).

| queue | worker kill | graceful term | pause (15 s) | broker restart | partition | disk full | poison (crash) |
|---|---|---|---|---|---|---|---|
| bullmq | 0 lost / 0 concurrent, ~1% redelivered (10) | n/t alone; in 20 mixed runs 11 lost in 7 runs, all long jobs stalled twice **[documented]** maxStalledCount=1 moves them to failed | 0 lost / 0 concurrent, 0.9% dup, 0.3% lease overlap (10) | 0 lost / 0 dup (10) | 0 lost / 0 concurrent; 1.7% dup at 15 s, 0 at 5 s (10 each) | n/t (Redis) | 2 starts per poison job, 0 healthy jobs unfinished (3) **[documented]** same stall limit |
| sidekiq | loses jobs: 22 of 1800 in 3/3 runs **[documented]** BasicFetch removes job at BRPOP, reliable fetch is Pro | `-t 5`: 0 lost (2+3); `-t 1`: 0 lost in 2 matrix runs, 1 loss in 4 of 7 smoke runs and 8/10 standalone **[fixed upstream]** sidekiq#7129, fixed by #7130 (refuses -t under 3 s) | 0 lost / 0 concurrent (3) | 0 lost / 0 concurrent (3) | loses jobs: 37 of 1800 in 3/3 runs **[by design, undocumented]** same class as kombu#305: Redis pops into a black-holed reply; the jobs never start, so the documented crash loss does not cover them | n/t (Redis) | 1 start per poison job, 10 healthy jobs never started over 3 runs (3) **[documented]** BasicFetch drops in-flight jobs of the crashed process |
| celery (default, ack on start) | loses jobs: 1.2% (10) **[documented]** at-most-once default | n/t alone | 0 lost / 0 concurrent (10) | 0.4% "lost" at 60 s drain (10); with 180 s drain 0 lost in 3/3, and in 2 runs a batch of 8 stranded in `unacked` after a restart ran ~100 s later (results-triage/celery-default-restart) **[documented]** kombu restore sweep, same as the reliable kill cell | loses 0.3-0.9% (10 each) **[fixed upstream]** kombu BRPOP window (kombu#305, open since 2014, fixed by PR #2831, merged 2026-11-28; A/B 0/1800 vs 9/1800 on main, reliable mode) | n/t (Redis) | not run separately |
| celery (reliable: acks_late + reject_on_worker_lost) | 0.6% "lost" at 60 s drain, all redelivered about 90-100 s later (10) **[documented]** kombu restore sweeps every ~100 s regardless of visibility_timeout (kombu PR #2755 docs, celery#4976) | 0 lost; 4-8 flagged concurrent per run at grace 10 s (3 runs, 5.4.0) **[harness]** not a real overlap: the first run (300 ms job, no END) started 550-1,330 ms before the re-run, so it was already dead; the checker counts a run without END as alive until its worker's EXIT, logged 3-100 ms after the re-run started; the re-run itself is the warm-shutdown redelivery of celery#3802 (D12, experiments/historical/BUGS.md), still seen on main | 0 lost / 0 concurrent (10) | 0 lost, 1.5% dup (10) | loses 0.2-0.5% (10 each); with 180 s drain exactly 3 per run stay lost **[fixed upstream]** kombu#305, fixed by PR #2831 (merged 2026-11-28; A/B 0/1800 vs 9/1800) | n/t (Redis) | up to 5,167 starts per poison job, 0 healthy jobs unfinished, 0 worker exits (3) **[documented]** reject_on_worker_lost warns of message loops |
| rq (6 x 1, supervised) | 0 lost / 0 concurrent (3) | 0 lost / 0 concurrent (4) | 0 lost / 0 concurrent (3) | 0 lost, 30 worker exits, supervisor restarts them (3); unsupervised: 546 of 600 lost (1 smoke run) **[documented]** worker exits on Redis error, needs a supervisor | 0 lost, 42 dup, 54 worker exits (3); unsupervised: same as restart **[documented]** | n/t (Redis) | up to 26 starts per poison job, 0 healthy jobs unfinished (3) **[documented]** work-horse fork isolates the crash |
| dramatiq | 0 lost / 0 dup (3; kill-only 3 more) | 0 lost / 0 concurrent (4) | 0 lost / 0 concurrent, 36 dup (14 lease overlap) (3) | loses jobs: 8 of 1800 in 1/3 runs; standalone with all-default broker 2/30 runs **[reported]** fetched messages stranded in a live worker's ack set (dramatiq#925) | 0 lost / 0 concurrent, 24 dup (3) | n/t (Redis) | up to 89 starts per poison job, 39 healthy jobs unfinished over 3 runs, all collateral recovered on the heartbeat timeout (3) |
| huey | loses jobs: 21 of 1800 in 3/3 runs **[documented]** Huey guide: "tasks that are mid-execution are lost and will not be retried automatically" ([guide](https://huey.readthedocs.io/en/latest/guide.html)) | loses jobs: 40 of 1600 in 4/4 runs (both grace values) **[documented]** same | 0 lost (3) | 0 lost (3) | loses jobs: 44 of 1800 in 3/3 runs **[by design, undocumented]** jobs lost before they start; the guide's crash statement covers mid-execution tasks only | n/t (Redis) | 1 start per poison job, 24 healthy jobs unfinished over 3 runs (3) **[documented]** at-most-once |
| resque | loses jobs: 23 of 1800 in 3/3 runs **[by design, undocumented]** at-most-once (each job runs in a forked child, nothing re-enqueues it); the README has no crash statement | loses jobs: 48 of 1600 in 4/4 runs **[by design, undocumented]** same | 0 lost (3) | loses jobs: 1392 of 1800 in 3/3 runs, 9 worker exits **[by design, undocumented]** worker exits on Redis error; unsupervised in this setup | loses jobs: 1504 of 1800 in 3/3 runs, 9 worker exits **[by design, undocumented]** same | n/t (Redis) | 1 start per poison job, 0 healthy jobs unfinished (3) **[by design, undocumented]** at-most-once; per-job fork |
| arq | 0 lost / 0 concurrent, 22 redelivered (3) | 0 lost / 0 concurrent (4) | loses jobs: 28 of 1800 in 3/3 runs **[documented]** the pause pushes running jobs past job_timeout (10 s here); arq fails timed-out jobs without retry (worker log: failed, TimeoutError) | loses jobs: 788 of 1800, 6 worker exits (3) **[known upstream]** worker exits on Redis ConnectionError (python-arq/arq#498) | loses jobs: 1536 of 1800, 9 worker exits (3) **[known upstream]** same (arq#498) | n/t (Redis) | 17 starts per poison job, 25 healthy jobs unfinished over 3 runs, collateral recovered on job timeout (3) |
| asynq | 0 lost / 0 concurrent (3) | 0 lost / 0 concurrent (4); jobs cancelled at a 1 s deadline are requeued | 0 lost / 0 concurrent (3); at 90 s pause 8 dup, all lease overlap | 0 lost / 0 concurrent (3) | 0 lost / 0 concurrent (3) | n/t (Redis) | 3 starts per poison job, 26 healthy jobs unfinished over 3 runs (3); standalone: recovered each ~66 s cycle but re-killed with the poison task (repros/asynq-poison-orphan), shared-process behaviour |
| faktory | 0 lost / 0 concurrent, 18 redelivered (3) | 0 lost / 0 concurrent (4) | 0 lost / 0 concurrent (3) | 0 lost / 0 concurrent (3) | 0 lost / 0 concurrent, 4 dup (3) | n/t | 2-3 starts per poison job, 6 healthy jobs unfinished over 3 runs, collateral recovered on reservation timeout (3) |
| agenda | n/t | n/t | n/t | n/t | n/t | n/t (Mongo) | up to 85 starts per poison job, 3 healthy jobs unfinished over 3 runs (3); no-fault double completion with default lockLimit (2 of 8 jobs, 3/3 trials) filed as agenda#1824 |
| apalis-redis | 0 lost, 0.3% dup (10) | n/t alone | 0 lost / 0 concurrent, 1.8% dup (10) | loses 95% **[reported]** worker exits on a ~250 ms Redis restart (apalis-redis#127); 0 lost when supervised (10) | 0 lost when supervised, 4.7-5.7% dup, 60 worker exits per cell (10 each) | n/t (Redis) | up to 98 starts per poison job, 18 healthy jobs unfinished over 3 runs (3) **[crash loop]** collateral of a loop still running at run end (last worker exit ~1-2 s before end): orphan recovery re-enqueues the poison job after every crash with no attempt limit |
| apalis-pg | 0 lost, 0.5% dup (10) | n/t alone | 0 lost, 3.9% dup, 1.5% lease overlap (10) | loses 28% when unsupervised (workers exit), 0 when supervised (10 each) **[reported]** same family as apalis-redis#127 | 0 lost when supervised, 0.7-2.2% dup (10 each) | 0 lost, 7 concurrent in 1/5 runs, 77 worker exits "Failed to poll backend" **[reported]** same family as #127 (5); the 7 concurrent may also be apalis#832 (4 s jobs vs a 6 s orphan timeout), not separated from the disk fault | up to 93 starts per poison job, 8 healthy jobs unfinished over 3 runs (3) **[crash loop]** same as apalis-redis |
| river | 0 lost / 0 concurrent, 8 dup (3) **[documented]** at-least-once: completion not yet persisted when killed | 0 lost / 0 concurrent (4) | 0 lost / 0 concurrent, 2 lease overlaps (3) | 0 lost / 0 concurrent (3) | 0 lost / 0 concurrent (3) | 0 lost / 0 concurrent (5, 2240 jobs) | up to 12 starts per poison job (run ended first), 24 healthy jobs unfinished over 3 runs, collateral recovered by the rescuer (3) **[documented]** crash counts as an attempt |
| oban | 0 lost / 0 concurrent (3) | 0 lost / 0 concurrent (4) | 0 lost / 0 concurrent, 20 dup, all lease overlap (3) | 0 lost / 0 concurrent (3; 3 more restart-only) | 0 lost / 0 concurrent (3) | 80% duty: 11 concurrent in 5/5 runs; realistic duty (2 x 5 s): 0 concurrent in 5/5. **[documented]** artifact of an almost always full disk, per FINDINGS | up to 25 starts per poison job, 14 healthy jobs unfinished over 3 runs, collateral recovered by the lifeline rescue (3) |
| pg-boss | 0 lost / 0 concurrent (3) | 0 lost / 0 concurrent (4) | 0 lost / 0 concurrent, 20 dup, all lease overlap (3) | 0 lost / 0 concurrent (3) | 0 lost / 0 concurrent (3) | 0 lost / 0 concurrent, 2 unexplained dups in 1/5 runs (5) **[expected]** first END inside a disk-full window: completion write failed, job re-run (at-least-once); both runs fell inside one disk-full window, and the checker only counts the disk-full/free moments as explanations | up to 18 starts per poison job, 15 healthy jobs unfinished over 3 runs, collateral recovered on expiry (3) |
| good_job | 0 lost / 0 concurrent (3) | 0 lost / 0 concurrent (4) | 0 lost / 0 concurrent (3) | 0 lost / 0 concurrent, 7 dup (3); standalone in production mode: the default advisory strategy re-runs 4/4 running jobs after one Postgres restart, on main and with PR #1889 **[reported]** context in good_job#1927, awaiting maintainer; skiplocked/hybrid double-runs seen only in development mode (repros/goodjob-pg-restart), and the mixed-fault runs were in development mode | 0 lost, 1 concurrent in 1/3 runs, 7 dup (3); dev-mode run, not counted | 0 lost, 5 unexplained dups in 2/5 runs (5) **[expected]** same as pg-boss: all first ENDs inside a disk-full window (development-mode run) | up to 819 starts per poison job, 10 healthy jobs unfinished over 3 runs, 15 concurrent; smoke: one poison job crash-loops the fleet (3) **[documented]** interrupted jobs retried without limit by default, InterruptErrors + retry_on bounds it |
| solid_queue (async supervisor) | 17 of 1800 marked failed, not retried, in 3/3 runs **[documented]** README: jobs of a SIGKILLed process fail with ProcessPrunedError | 0 lost / 0 concurrent (4) | 0 lost / 0 concurrent (3) | 0 lost, 4 dup (3); restart-only with 10 restarts: 7, 5, 2 concurrent **[reported]** standalone 4/5 trials, FinalizationError path, upstream solid_queue[rails/solid_queue#842](https://github.com/rails/solid_queue/issues/842) | 0 lost / 0 concurrent (3) | 12 concurrent in 4/5 runs at 80% duty; 4 concurrent in 1/5 at realistic duty **[reported]** same [rails/solid_queue#842](https://github.com/rails/solid_queue/issues/842) path triggered by disk full alone | 1 start per poison job, 35 healthy jobs unfinished over 3 runs (3) **[documented]** jobs of a crashed process fail with ProcessPrunedError |
| graphile-worker | loses jobs: 24 in 3/3 runs **[documented]** 4 h lock, killed jobs recover only after 4 h (FINDINGS disclosure) | loses jobs: 40 of 1600 in 4/4 runs **[reported]** jobs aborted by graceful shutdown stay locked 4 h (graphile/worker#663) | 0 lost / 0 concurrent (3) | loses jobs: 764 in 2/3 runs, 6 worker exits **[reported]** restart errors not retryable, worker exits (graphile/worker#662) | loses jobs: 848 of 1800, 9 worker exits (3) **[reported]** same (graphile/worker#662) | 0 lost / 0 concurrent, 142 dup (5) | 1 start per poison job, 20 healthy jobs unfinished over 3 runs, collateral held by the 4 h lock (3) **[documented]** |

## Notes per queue

- **bullmq**: at-least-once with stalled-job recovery. The only losses seen are long jobs that stalled twice and were
  moved to `failed` by the default stall limit.
- **sidekiq** (OSS, BasicFetch): at-most-once on crash by documented design; partition loss (jobs popped into a lost
  reply, never started) follows from the same fetch but is not documented. A short `-t` loses the
  requeued job at shutdown (sidekiq#7129; fixed by sidekiq#7130, merged 2026-11-29: Sidekiq refuses to start with a shutdown timeout under 3 s); the default 25 s is not affected.
- **celery**: default mode loses on kill as documented. Reliable mode redelivers killed tasks, but only after the kombu
  restore sweep (about 100 s here). Partition loss comes from kombu's BRPOP then separate `unacked` write
  (kombu#305, fixed by kombu PR #2831, merged 2026-11-28).
- **rq**: clean when workers are supervised; without a supervisor the workers exit on a broker restart or partition and
  nothing runs the rest. RQ's docs do not say what happens to a running job on a crash.
- **dramatiq**: clean on kill. One of 3 runs lost 8 jobs under broker restart, and a standalone all-default repro lost
  jobs in 2 of 30 runs: messages fetched just before the restart stay in a live worker's ack set (reported as
  dramatiq#925).
- **huey**, **resque**: at-most-once by design; both lose in-flight jobs on kill and on TERM. Huey documents this;
  Resque's README does not. Resque lost most of the workload under restart and partition because workers exited.
- **arq**: clean on kill and TERM. Loses jobs under pause (job_timeout, by design) and loses most of the workload under
  broker restart and partition because the worker exits on a Redis ConnectionError (python-arq/arq#498).
- **faktory**: clean on every fault tested; re-delivers after its reservation timeout.
- **agenda**: no per-fault matrix; see poison numbers, the D14 runs and agenda#1824 (double run with default
  `lockLimit`, no faults needed).
- **asynq**: clean everywhere tested; requeues jobs cancelled at a short shutdown deadline.
- **apalis (redis, postgres)**: no loss while supervised; the worker exits on a transient broker error and loses
  nothing only because the harness restarts it (apalis-redis#127).
  Separately, with no faults at all, a task running longer than the orphan timeout is re-run by another worker while
  its own worker is still running it **[reported]** (apalis#832; default Config, apalis 1.3.0, standalone repro in
  `repros/apalis-pg-heartbeat/`). The matrix cells above use 300 ms jobs and are not affected; cells with long jobs
  (harsh mix, disk full, D14 term-start) can include it.
- **river**, **oban**, **pg-boss**: clean at-least-once on every fault tested; duplicates are explained by leases or by
  a completion not persisted before a kill. Oban's disk-full overlaps only appeared at an unrealistic 80% duty.
- **good_job**: double execution after a Postgres restart with two worker processes (reproduced, root-caused,
  reported as good_job#1927; the maintainer considers a database restart exceptional). Clean on kill and pause.
- **solid_queue**: async mode releases a running job's claim after a failed finalize (DB restart or disk full) and
  another worker starts it (solid_queue#842). Kill marks the killed process's jobs as failed, as the README documents.
  Fork mode could not be run on this machine.
- **graphile-worker**: kill loses jobs for the 4 h lock window by design. Broker restart and partition losses come from
  workers that exit on connection errors (graphile/worker#662); jobs aborted at graceful shutdown stay locked 4 h
  (graphile/worker#663).

## Limits

- One macOS machine with Docker; broker and workers share the CPU, so timing-sensitive cells (leases, heartbeats)
  can be affected by contention. One apalis-redis result was attributed to this.
- Short runs (30-60 s of faults, 600 jobs, 3 faults per run) and 2-10 seeds per cell. A 0 means none seen in those
  runs, not that it cannot happen.
- Settings are not each queue's production defaults: short leases (6-10 s), 1 s retry delays, supervised workers for
  apalis and rq, async mode for Solid Queue. Disclosures are listed in FINDINGS.md.
- Different cells come from different campaigns (checker versions v0.3 to v0.5, d10, harsh), so run counts differ
  and cells are not pooled. All runs with event logs were re-scored with checker 0.6 on 2026-11-30 and the d10
  counts above match that re-score.
- Platform: selected cells (Sidekiq kill/partition, Huey kill, Graphile term/restart, arq restart/partition, River
  kill/restart) were re-run on GitHub-hosted Ubuntu runners with the same flags and seeds
  (`.github/workflows/linux-replication.yml` on the `linux-replication` branch); every cell got the same verdict.
- Results are observations of one workload, not proofs, and triage verdicts are only as good as what FINDINGS.md
  records. Items marked [untriaged] should not be read as bugs.
