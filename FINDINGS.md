# Findings log (raw numbers; each row links to a results/ file of that tag)

## 2026-11-25 — asyncq (fixes released in 0.2.0), 200 jobs, 3 workers × 4 concurrency, stuck timeout 2s
| # | Bug | How found | Evidence | Status |
|---|---|---|---|---|
| 1 | Worker never sends heartbeats → jobs longer than stuck timeout reaped and re-run while running | code review + unit test | 1 job ran 5× in 2.5s (`asyncq/tests/long_job_heartbeat.rs`) | fixed, test passes; long-job chaos run clean |
| 2 | Redis reaper not exclusive: every worker reaps, ZREM result ignored → same job pushed twice, two workers run it at the same ms | `--fault kill` and `broker-restart` | before: kill 5/200 concurrent, broker-restart 3/200 (seed 1); after: 0/200 on seeds 1–3 | fixed (ZREM return as claim) |
| 3 | No fencing: a stale (paused) worker could ack/nack a job re-claimed by another worker; Postgres ack/nack didn't even check status | `--fault pause` | overlap itself is inherent to leases (now reported as `lease_overlap`, 4/200); stale ack now refused | FIXED (`ack_claim`/`nack_claim`, attempt as fencing token; tests on all 3 backends) |
| 4 | Reaped jobs never dead-lettered (all backends); Redis also decremented `attempt` → job that crashes its worker loops forever | code review | test: job claimed exactly `max_attempts` times then dead | FIXED |

Expected (not bugs): `kill` → 4 redelivered per run; Redis `broker-restart` → 3 sequential duplicate completions (ack lost during restart).
Postgres: kill and broker-restart clean (seed 1 only — run more seeds before claiming).

### asyncq after fixes — 24-run matrix (2 backends × 4 faults × 3 seeds): 0 lost, 0 concurrent in all runs.
Residual (expected): kill → 4 redelivered; pause → 4 lease_overlap; broker-restart → 2–12 sequential duplicate completions (ack lost during outage; improvement: retry ack).

## 2026-11-25 — apalis 1.2.0 (apalis-redis, apalis-postgres), same workload
| Finding | Evidence | Status |
|---|---|---|
| apalis-redis: Redis restart (~250 ms) → `Worker::run()` returns `Err(PollNextError(broken pipe))`; no in-process recovery | 9/9 harness runs; standalone repro | Robustness issue, no data loss. Related to #76 (closed via #102) in apalis-dev/apalis-redis |
| apalis-redis: the opt-in fix, `Monitor::should_restart`, restarts the worker under the same name; `register_worker.lua` rejects it ("worker is still active within threshold") for ~30 s, and restarts have no backoff | 95,688 failed restarts in ~25 s; Redis 14,281 ops/s vs 18 steady; worker CPU 34% | Reported: apalis-dev/apalis-redis#127 (2026-11-26) |
| Workaround: new worker name per restart → recovers in <10 s; old worker's in-flight jobs re-enqueued after `orphaned_duration` (default 300 s; observed +300–330 s) | 60/60 jobs completed, 8 ran twice (acks lost — at-least-once) | confirmed |
| apalis-postgres: no lost or concurrent executions under kill / pause / broker-restart | 9 runs (checker v0.1) | clean; re-running in v0.2 matrix |

**Retracted during analysis (do not report):**
- "in-flight jobs of a dead worker are never recovered" (2026-11-26) → I assumed `missed_heartbeats` defaults to 3 (90 s); it is 10 (300 s). Recovery observed at +300–330 s.
- "56–68 jobs lost" on Redis restart → actually workers exited; jobs were still in Redis.
- "4–14 concurrent executions" → checker bug (self-exited workers' executions weren't closed). Fixed in chaos.py.
- "killing one worker makes healthy workers exit (`worker not registered`)" → only with my aggressive 2s orphan window; gone at 10s. My config, not an apalis bug.

**Method caveat:** before jitter was added (2026-11-25), seeds only changed which worker was hit, not when; earlier per-seed results are not independent samples.

## 2026-11-25 — Celery 5.4.0 (Redis broker, prefork pool, concurrency 4, prefetch 1, visibility_timeout 2s)
| Mode | kill | pause | broker-restart |
|---|---|---|---|
| default (ack on start) | **4–8/200 lost** per run | clean | 0–1 sequential dups |
| reliable (`acks_late` + `reject_on_worker_lost`) | 0 lost; 4–8 redelivered | clean (no redelivery observed) | **24–44/200 sequential dups** |

- default-mode loss matches Celery's documented at-most-once default — expected, not a bug.
- reliable mode delivers at-least-once as documented.
- Open: broker-restart duplicates in reliable mode (12–22%) are much higher than asyncq (1–6%); cause not investigated.
- Open: pause produced no redelivery despite pause (5s) > visibility_timeout (2s); needs a dedicated test before any claim.
- 3 seeds per cell; not yet enough for rates with confidence intervals.

## Methodology change — 2026-11-26 (checker v0.2)
All results above were produced with checker v0.1 settings that differed per queue (e.g. apalis 2 s vs 10 s
orphan windows) and are archived, not pooled. The v0.2 matrix (`run_matrix.sh`) uses identical settings for
every queue (10 s failure budget, 15 s pause, jittered faults, 10 seeds per cell) and is summarized with
`report.py` (rates with 95% Wilson intervals). Paper numbers will come only from v0.2 runs.

## 2026-11-26 — v0.2 matrix results (identical settings for all queues)
Settings: 200 jobs/run, 3 workers × 4 concurrency, 10 s failure budget, faults every ~5 s (jittered) for 30 s,
15 s pause, 60 s drain; 10 seeds per fault (30 for Celery reliable broker-restart), 3 for the no-fault baseline.
Rates are over all jobs in the cell with 95% Wilson intervals (descriptive; jobs within a run are not independent).

| queue | backend | mode | fault | runs | lost | concurrent | dup_complete | lease_overlap | redelivered | worker_exits |
|---|---|---|---|---|---|---|---|---|---|---|
| apalis | postgres | - | broker-restart | 10 | 0.1% [0.0–0.3] | 0 | 1.8% [1.3–2.5] | 0 | 0.4% [0.2–0.8] | 16 |
| apalis | postgres | - | broker-restart (supervised) | 10 | 0 | 0 | 4.6% [3.8–5.6] | 0 | 1.1% [0.7–1.6] | 16 |
| apalis | postgres | - | kill | 10 | 0 | 0 | 0.9% [0.6–1.4] | 0 | 0.9% [0.6–1.5] | 0 |
| apalis | postgres | - | none | 3 | 0 | 0 | 0 | 0 | 0 | 0 |
| apalis | postgres | - | pause | 10 | 0 | 0 | 4.0% [3.3–5.0] | 1.6% [1.2–2.3] | 0 | 0 |
| apalis | redis | - | broker-restart | 10 | 0.8% [0.5–1.3] | 0 | 0 | 0 | 0 | 24 |
| apalis | redis | - | broker-restart (supervised) | 10 | 0 | 0 | 3.3% [2.6–4.2] | 0 | 0.8% [0.5–1.3] | 57 |
| apalis | redis | - | kill | 10 | 0 | 0 | 2.1% [1.6–2.8] | 0 | 1.6% [1.1–2.2] | 0 |
| apalis | redis | - | none | 3 | 0 | 0 | 0 | 0 | 0 | 0 |
| apalis | redis | - | pause | 10 | 0 | 0 | 3.1% [2.4–4.0] | 1.4% [1.0–2.0] | 0.7% [0.4–1.2] | 10 |
| asyncq | postgres | - | broker-restart | 10 | 0 | 0 | 0 | 0 | 0 | 0 |
| asyncq | postgres | - | kill | 10 | 0 | 0 | 0 | 0 | 1.5% [1.1–2.1] | 0 |
| asyncq | postgres | - | none | 3 | 0 | 0 | 0 | 0 | 0 | 0 |
| asyncq | postgres | - | pause | 10 | 0 | 0 | 1.4% [1.0–2.0] | 1.4% [1.0–2.0] | 0 | 0 |
| asyncq | redis | - | broker-restart | 10 | 0 | 0 | 0 | 0 | 0 | 0 |
| asyncq | redis | - | kill | 10 | 0 | 0 | 0.1% [0.1–0.4] | 0 | 1.2% [0.8–1.8] | 0 |
| asyncq | redis | - | none | 3 | 0 | 0 | 0 | 0 | 0 | 0 |
| asyncq | redis | - | pause | 10 | 0 | 0 | 1.3% [0.9–1.9] | 1.3% [0.9–1.9] | 0 | 0 |
| celery | redis | default | broker-restart | 10 | 0 | 0 | 0 | 0 | 0 | 0 |
| celery | redis | default | kill | 10 | 1.5% [1.1–2.1] | 0 | 0 | 0 | 0 | 0 |
| celery | redis | default | none | 3 | 0 | 0 | 0 | 0 | 0 | 0 |
| celery | redis | default | pause | 10 | 0 | 0 | 0 | 0 | 0 | 0 |
| celery | redis | reliable | broker-restart | 30 | 0.0% [0.0–0.1] | 0 | 0.1% [0.1–0.3] | 0 | 0 | 0 |
| celery | redis | reliable | kill | 10 | 0 | 0 | 0 | 0 | 2.0% [1.5–2.7] | 0 |
| celery | redis | reliable | none | 3 | 0 | 0 | 0 | 0 | 0 | 0 |
| celery | redis | reliable | pause | 10 | 0 | 0 | 0 | 0 | 0 | 0 |

**Reading the table**
- asyncq 0.2.0: 0 lost and 0 concurrent in every cell. Residuals are at-least-once redelivery and pause-induced
  lease overlap. Its 3 duplicate completions under `kill` (redis) were all jobs whose worker was killed 170–210 ms
  after the job finished but before the ack — expected under at-least-once.
- apalis-redis: worker exits on broker restart in every seed (#127). `lost` there = jobs left in Redis with no
  live worker at run end, not deleted data. Under `pause`, workers exit with "Heartbeat failed: worker not
  registered" — a paused worker declared dead stops on resume; this looks like intended fencing, not a bug.
- apalis-postgres: worker exits under broker restart (`Connection reset by peer`) in 7/10 runs, plain and supervised.
  Intermittent: it happens when a fetch or heartbeat query is in flight as the connection drops (single worker:
  6/6 at restart +3 s/+6 s after start, 0/6 at +2 s/+4 s). Repro: `repros/apalis-postgres-restart/`.
  Root cause shared with #127: apalis-core 1.2.0 `backend/persistence/mod.rs` moves the worker to `State::Dead`
  on any `fetch_next` error (l. 348–351) or heartbeat error (ProcessEvents, l. 251–254 / 278).
- Celery default: 1.5% of jobs lost under kill — Celery's documented default (ack on start).
- Celery reliable: 0 lost under kill; under broker restart 1 job in 6,000 (1 of 30 runs) was never delivered.
  Cause unknown (that run predates the end-of-run broker dump). Open, not a claim.

**Retracted 2026-11-26**
- "Celery reliable mode: 12–22% duplicates on broker restart" (v0.1) → caused by my 2 s visibility_timeout, which is
  shorter than Celery's docs advise; with 10 s it is 0.1%.

## Data
`data/results-v0.2-2026-11-26.tar.gz`: raw per-run events, verdicts and broker dumps for the v0.2 matrix.
Regenerate the table: `mkdir r && tar -xzf data/results-v0.2-2026-11-26.tar.gz -C r && python3 report.py r`.

## 2026-11-26 — Checker v0.3 and what it changed
**Methodology flaw in v0.2 (affects the table above):** runs ended when all jobs finished, so faster queues
received fewer faults (e.g. asyncq got 1 broker restart per run, Celery 3+ kills). Cross-queue comparisons in the
v0.2 table therefore used **unequal fault exposure**. v0.3 fixes this:
- steady arrivals (`--rate` jobs/s for the whole fault window), so every queue is busy when faults hit;
- exactly `--faults N` faults per run (one per equal slot, jittered); non-blocking pauses;
- `faults_injected` recorded per run and shown as `faults/run` in `report.py`;
- `dup_unexplained`: duplicate completions not accounted for by a kill/exit/pause of the involved workers or a
  broker restart in between — the residue that needs a human look;
- control: asyncq **0.1.9** (known double-reap bug) is flagged in every seed (8 concurrent + 8 unexplained
  duplicates per run), so the new rules do not hide real bugs.

**asyncq bug #5 (found with v0.3), fixed in 0.2.1:** every Redis state transition (claim, reap, ack/nack,
delayed promotion) ran as several commands; a worker killed in between stranded the job in no structure.
Stress test (kill every 0.2 s, 100 jobs/s, 2 × 120 s per version), both versions installed from crates.io.
Regenerate: `experiments/asyncq-redis-atomicity/run.sh`; raw data `data/asyncq-redis-atomicity-2026-11-26.tar.gz`.

| version | jobs | kills | lost | concurrent | orphaned job hashes at end |
|---|---|---|---|---|---|
| asyncq 0.2.0 | 24,000 | 1,200 | **22** | 0 | 198, 220 |
| asyncq 0.2.1 (all transitions atomic) | 24,000 | 1,200 | **0** | 0 | 0, 0 |

(An earlier, unarchived run gave 23 lost for 0.2.0; an intermediate local build with only `claim` made atomic still
lost 12 — its raw data was not kept, so it is not in the table.)

**BullMQ 6.7.10 adapter added** (Redis; `maxStalledCount` left at default 1). Smoke runs only so far; results come
from the v0.3 matrix.

## 2026-11-26 — v0.3 matrix (284 runs), verdicts from checker v0.4
Workload: 20 jobs/s for 30 s (600 jobs/run), exactly 3 faults per run, 3 workers × 4, 10 s failure budget, 15 s pause.
Raw runs: `data/results-v0.3-2026-11-26.tar.gz`. Verdicts: `python3 reanalyze.py <runs> <out> && CHECKER_VERSION=0.4 python3 report.py <out>`.
Checker v0.4 = v0.3 plus one rule: an overlap or duplicate is a lease case (not a bug) when a worker froze past the
lease shortly *before* starting the job (it ran a stale claim). Re-applying v0.3 offline reproduced all 284 stored
verdicts exactly, so the re-analysis is faithful. Trade-off: the rule is more conservative — the control's `pause`
cell drops from 0.8% to 0.2% concurrent.

| queue | backend | mode | fault | runs | faults/run | jobs | lost | concurrent | dup_complete | dup_unexplained | lease_overlap | redelivered | worker_exits |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| apalis | postgres | - | broker-restart | 10 | 3.0 | 4180 | 28.0% [26.7–29.4] | 0 | 0.0% [0.0–0.2] | 0 | 0 | 0.0% [0.0–0.2] | 13 |
| apalis | postgres | - | broker-restart (supervised) | 10 | 3.0 | 4040 | 0 | 0 | 1.0% [0.8–1.4] | 0 | 0 | 0.3% [0.2–0.6] | 6 |
| apalis | postgres | - | kill | 10 | 3.0 | 6000 | 0 | 0 | 0.5% [0.3–0.7] | 0 | 0 | 0.9% [0.7–1.2] | 0 |
| apalis | postgres | - | none | 3 | 0.0 | 1800 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| apalis | postgres | - | pause | 10 | 3.0 | 6000 | 0 | 0 | 3.9% [3.5–4.5] | 0 | 1.5% [1.2–1.8] | 0 | 0 |
| apalis | redis | - | broker-restart | 10 | 3.0 | 6000 | 95.4% [94.9–95.9] | 0 | 0 | 0 | 0 | 0 | 30 |
| apalis | redis | - | broker-restart (supervised) | 10 | 3.0 | 6000 | 0 | 0 | 3.6% [3.1–4.1] | 0 | 0 | 1.2% [1.0–1.5] | 90 |
| apalis | redis | - | kill | 10 | 3.0 | 6000 | 0 | 0 | 0.3% [0.2–0.4] | 0 | 0 | 1.0% [0.8–1.3] | 0 |
| apalis | redis | - | none | 3 | 0.0 | 1800 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| apalis | redis | - | pause | 10 | 3.0 | 6000 | 0 | 0 | 1.8% [1.5–2.2] | 0 | 0.7% [0.5–0.9] | 0.5% [0.4–0.8] | 20 |
| asyncq | postgres | - | broker-restart | 10 | 3.0 | 3460 | 0 | 0 | 1.4% [1.0–1.8] | 0 | 0 | 0 | 0 |
| asyncq | postgres | - | kill | 10 | 3.0 | 6000 | 0 | 0 | 0 | 0 | 0 | 0.8% [0.6–1.0] | 0 |
| asyncq | postgres | - | none | 3 | 0.0 | 1800 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| asyncq | postgres | - | pause | 10 | 3.0 | 6000 | 0 | 0 | 1.4% [1.1–1.7] | 0 | 1.2% [1.0–1.5] | 0 | 0 |
| asyncq | redis | - | broker-restart | 10 | 3.0 | 6000 | 0 | 0 | 0.3% [0.2–0.5] | 0 | 0 | 0 | 0 |
| asyncq | redis | - | kill | 10 | 3.0 | 6000 | 0 | 0 | 0 | 0 | 0 | 0.8% [0.6–1.1] | 0 |
| asyncq | redis | - | none | 3 | 0.0 | 1800 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| asyncq | redis | - | pause | 10 | 3.0 | 6000 | 0 | 0 | 1.4% [1.1–1.7] | 0 | 1.2% [0.9–1.5] | 0 | 0 |
| asyncq-0.1.9 | redis | - | broker-restart | 10 | 3.0 | 6000 | 0 | 0.6% [0.4–0.8] | 0.6% [0.4–0.8] | 0.6% [0.4–0.8] | 0 | 0 | 0 |
| asyncq-0.1.9 | redis | - | kill | 10 | 3.0 | 6000 | 0 | 1.1% [0.9–1.4] | 1.1% [0.9–1.4] | 1.1% [0.9–1.4] | 0 | 0.8% [0.6–1.0] | 0 |
| asyncq-0.1.9 | redis | - | none | 3 | 0.0 | 1800 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| asyncq-0.1.9 | redis | - | pause | 10 | 3.0 | 6000 | 0 | 0.2% [0.1–0.4] | 1.7% [1.4–2.0] | 0.2% [0.1–0.4] | 1.3% [1.0–1.6] | 0 | 0 |
| bullmq | redis | - | broker-restart | 10 | 3.0 | 6000 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| bullmq | redis | - | kill | 10 | 3.0 | 6000 | 0 | 0 | 0 | 0 | 0 | 1.0% [0.8–1.3] | 0 |
| bullmq | redis | - | none | 3 | 0.0 | 1800 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| bullmq | redis | - | pause | 10 | 3.0 | 6000 | 0 | 0 | 0.9% [0.7–1.2] | 0 | 0.3% [0.2–0.5] | 0 | 0 |
| celery | redis | default | broker-restart | 10 | 3.0 | 6000 | 0.4% [0.3–0.6] | 0 | 0 | 0 | 0 | 0 | 0 |
| celery | redis | default | kill | 10 | 3.0 | 6000 | 1.2% [1.0–1.5] | 0 | 0 | 0 | 0 | 0 | 0 |
| celery | redis | default | none | 3 | 0.0 | 1800 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| celery | redis | default | pause | 10 | 3.0 | 6000 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| celery | redis | reliable | broker-restart | 10 | 3.0 | 6000 | 0 | 0 | 1.5% [1.3–1.9] | 0 | 0 | 0 | 0 |
| celery | redis | reliable | kill | 10 | 3.0 | 6000 | 0.6% [0.4–0.8] | 0 | 0 | 0 | 0 | 0.4% [0.3–0.6] | 0 |
| celery | redis | reliable | none | 3 | 0.0 | 1800 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| celery | redis | reliable | pause | 10 | 3.0 | 6000 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |

**Reading it**
- Only the known-buggy control (asyncq 0.1.9) has `concurrent` / `dup_unexplained` > 0, under all three faults.
- apalis broker-restart `lost` (Redis 95%, Postgres 28%) = workers exited (#127) and nothing ran the rest; with a
  supervisor 0 lost.
- Celery default: lost under kill (documented ack-on-start default).
- Celery reliable (`acks_late` + `reject_on_worker_lost`): the 0.6% "lost" under kill is **delayed redelivery, not
  loss**. With one kill and a 180 s drain, every killed in-flight task was redelivered, but ~90–100 s after the kill
  (`visibility_timeout` = 10 s). Cause: kombu 5.6.2 schedules `maybe_restore_messages` every 10 s and
  `restore_visible` scans only every 10th call, so unacked messages are swept about every 100 s whatever the
  timeout. Related open items: kombu PR #2755 (docs on restore sweeps), celery #4976. Data:
  `data/celery-restore-delay-2026-11-26.tar.gz`. The matrix's 60 s drain was shorter than the sweep period.

## 2026-11-27 — Network-partition fault (checker v0.5) and a harness bug
Partitions via Toxiproxy (`timeout` toxic, both directions: traffic black-holed, connections hang); producer talks to
the broker directly so only consumers are cut off. Smoke runs: asyncq 0.2.1 lost 0 / concurrent 0 at 5 s and 15 s;
the 0.1.9 control is flagged at 5 s (masked as lease overlap at 15 s — a known limit of the conservative rule).

**Retracted (harness bug, not a queue bug):** the first partition matrix showed asyncq losing up to 32% of jobs after
15 s partitions. Cause: when two 15 s partitions overlapped, a Toxiproxy conflict crashed `chaos.py` before it killed
its workers; 30 orphaned worker processes kept running and consumed jobs from every later partition run on the same
ports, completing them invisibly (the database showed 600/600 completed while the harness saw ~125). Fixed in the
harness: overlapping partitions are deferred, a failed fault is logged instead of crashing the run, workers are killed
in a `finally` block, and every run first kills leftover worker groups recorded in `.chaos-workers.pids` (tested with
SIGINT and SIGKILL of the harness). Contaminated runs are archived, not used; the partition matrix is being re-run.

### Clean partition matrix (checker v0.5, 160 runs, after the harness fix)
Two partitions per run (5 s or 15 s; the lease is 10 s), 20 jobs/s for 30 s. apalis run with `--supervise`.
Raw data: `data/results-partition-v0.5-2026-11-27.tar.gz`.

| queue | backend | mode | fault | runs | faults/run | jobs | lost | concurrent | dup_complete | dup_unexplained | lease_overlap | redelivered | worker_exits |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| apalis | postgres | - | partition 15s (supervised) | 10 | 2.0 | 6000 | 0 | 0 | 2.2% [1.9–2.6] | 0 | 0 | 0 | 11 |
| apalis | postgres | - | partition 5s (supervised) | 10 | 2.0 | 6000 | 0 | 0 | 0.7% [0.5–0.9] | 0 | 0 | 0 | 6 |
| apalis | redis | - | partition 15s (supervised) | 10 | 2.0 | 6000 | 0 | 0 | 4.7% [4.2–5.3] | 0 | 0 | 0 | 60 |
| apalis | redis | - | partition 5s (supervised) | 10 | 2.0 | 6000 | 0 | 0 | 5.7% [5.1–6.3] | 0 | 0 | 0 | 60 |
| asyncq | postgres | - | partition 15s | 10 | 2.0 | 6000 | 0 | 0 | 1.1% [0.9–1.4] | 0 | 0.8% [0.6–1.0] | 0 | 0 |
| asyncq | postgres | - | partition 5s | 10 | 2.0 | 6000 | 0 | 0 | 0.1% [0.1–0.3] | 0 | 0 | 0 | 0 |
| asyncq | redis | - | partition 15s | 10 | 2.0 | 6000 | 0 | 0 | 3.5% [3.1–4.0] | 0 | 0 | 0 | 0 |
| asyncq | redis | - | partition 5s | 10 | 2.0 | 6000 | 0 | 0 | 1.9% [1.6–2.3] | 0 | 0 | 0 | 0 |
| asyncq-0.1.9 | redis | - | partition 15s | 10 | 2.0 | 6000 | 0.1% [0.0–0.1] | 1.4% [1.1–1.7] | 3.1% [2.7–3.5] | 1.4% [1.1–1.7] | 1.6% [1.3–2.0] | 0 | 0 |
| asyncq-0.1.9 | redis | - | partition 5s | 10 | 2.0 | 6000 | 0.1% [0.1–0.3] | 1.5% [1.2–1.8] | 2.1% [1.8–2.5] | 0 | 0 | 0 | 0 |
| bullmq | redis | - | partition 15s | 10 | 2.0 | 6000 | 0 | 0 | 1.7% [1.4–2.0] | 0 | 0 | 0 | 0 |
| bullmq | redis | - | partition 5s | 10 | 2.0 | 6000 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| celery | redis | default | partition 15s | 10 | 2.0 | 6000 | 0.3% [0.2–0.5] | 0 | 0.5% [0.3–0.7] | 0 | 0 | 0 | 0 |
| celery | redis | default | partition 5s | 10 | 2.0 | 6000 | 0.9% [0.7–1.1] | 0 | 0.4% [0.2–0.6] | 0 | 0 | 0 | 0 |
| celery | redis | reliable | partition 15s | 10 | 2.0 | 6000 | 0.2% [0.1–0.4] | 0 | 0.6% [0.5–0.9] | 0 | 0 | 0 | 0 |
| celery | redis | reliable | partition 5s | 10 | 2.0 | 6000 | 0.5% [0.4–0.8] | 0 | 0.6% [0.4–0.8] | 0 | 0 | 0 | 0 |

- asyncq 0.2.1: 0 lost, 0 concurrent on both backends at both lengths (the earlier "loss" was the orphan bug).
- Control (asyncq 0.1.9) still flagged (~1.5% concurrent), so detection works under partitions.
- apalis-redis workers exit even on 5 s partitions (60 exits/cell; same class as #127); the supervisor keeps 0 lost.
- Celery loses 0.2–0.9% under partitions in both modes. With a 180 s drain (reliable mode, 5 s partitions, 3 seeds)
  exactly **3 jobs per run** are still lost — 3 consecutive ids enqueued during a partition, never started, and absent
  from Redis (no queue entry, no `unacked` record). One per worker: each consumer's in-flight `BRPOP` removed a message
  whose reply was black-holed, and the second command that records it in `unacked` never ran. This reproduces
  **kombu #305** (fix in open PR #2831) under a network partition. Data: `data/celery-partition-loss-2026-11-27.tar.gz`.


### kombu PR #2831 under network partitions (2026-11-27)
Celery 5.7.0, Python 3.12, redis-py 6.4.0, reliable mode (`acks_late` + `reject_on_worker_lost`), prefork 3 × 4,
two 5 s partitions per run (consumers only), 180 s drain, 3 seeds per arm. Code path confirmed with Redis
`INFO commandstats`.

| kombu | consumer commands | lost |
|---|---|---|
| main @ 7b36dbf | `BRPOP` (1,122 calls/run) | **9 / 1,800** (3 per run, one per worker, never started) |
| PR #2831 @ 513dd663 | `BLPOP` wake list + Lua pop, no `BRPOP` | **0 / 1,800** |

On main each consumer's in-flight `BRPOP` removes a message whose reply is black-holed, and the separate `unacked`
write never happens (kombu #305). With the PR the pop and the `unacked` write are one script, and no message was lost.
Data: `data/kombu-pr2831-partition-ab-2026-11-27.tar.gz`.

Method notes (earlier attempts discarded): an install by abbreviated commit hash silently installed an older kombu
without the PR (caught by checking for the PR's functions and by command stats); Celery 5.4.0's prefork pool fails on
Python 3.12/macOS without `FORKED_BY_MULTIPROCESSING=1`. The harness now marks runs with zero completions INVALID.

## 2026-11-28 — Sidekiq 8.1.7 (OSS) adapter: smoke results and a shutdown bug with short timeouts

New adapter `adapters/sidekiq` (Ruby 4.0.10, sidekiq 8.1.7 = latest, default BasicFetch). Sidekiq OSS has no
visibility timeout, so `--stuck-ms` does not apply. Smoke, seed 1, 600 jobs, 3 faults, 3 workers × 4:

| fault | lost | verdict |
|---|---|---|
| none / pause / broker-restart | 0 | clean |
| kill | 3 | expected: BasicFetch removes the job at `BRPOP`; Sidekiq documents in-flight loss on crash (reliable fetch is Pro) |
| partition (5 s) | 24 (two blocks of 12 = every blocked `BRPOP`) | expected, same class as kombu #305: Redis pops into a black-holed reply |
| term, `-t 1` | 1 in 4 of 7 runs | **bug, below** |
| term, `-t 5` | 0 / 3 runs | clean |

**Short-timeout shutdown loss.** With `-t 1` or `-t 2`, the job that hard shutdown "pushes back to Redis" is often
lost (standalone `repros/sidekiq-term-loss/minimal.rb`, one process, TERM at a random point: `-t 1` 8/10,
`-t 2` 6/10, `-t 3` 0/10). Traced cause: idle processors stay blocked in a 2 s `BRPOP` started before the TERM;
`wait_for` starts hard shutdown ~0.5 s before the deadline; `bulk_requeue` pushes the job, Redis serves it to a
blocked `BRPOP` of the same process, and `processor.kill` drops it (same millisecond in the trace). Jobs pushed
between the kill and process exit are lost the same way. The default `-t 25` is not affected. Reported as sidekiq/sidekiq#7129
(2026-11-28); the maintainer replied that `-t` this low is not a reasonable value: works as designed. Harness consequence: Sidekiq `term` runs use `--grace-s >= 5` for the
matrix; the `-t <= 2` case is reported as this finding, not mixed into the headline numbers.

Method notes: first smoke discarded (adapter loaded itself twice via `-r`; archived in
`results-sidekiq-smoke/archive-doubleload/`); one trace set discarded (worker stderr shared across seeds:
`results-sidekiq-trace-mixed/`).

## 2026-11-28 — Asynq v0.26.0 adapter: smoke results (all clean)

New adapter `adapters/hibiken-asynq` (Go 1.25, asynq v0.26.0 = latest). Only non-default setting: `RetryDelayFunc`
= 1 s (default 15 s+) so runs drain. Asynq's 30 s lease is fixed, so `--stuck-ms` does not apply; drain 150 s.

| run | lost | dup | notes |
|---|---|---|---|
| none (300 jobs) | 0 | 0 | |
| kill / term (grace 5 s) / pause 15 s / broker-restart / partition 5 s (600 jobs each) | 0 | 0 | kill: 4 redelivered |
| term, grace 1 s, 8 s jobs (200 jobs, 2 seeds) | 0 | 0 | 4 and 8 cancelled at the deadline, all redelivered |
| pause 90 s (> 30 s lease + recoverer) | 0 | 8 | all 8 are `lease_overlap` (inherent to leases), none unexplained |

Asynq requeues jobs cancelled at a 1 s shutdown deadline, the case where Sidekiq (above) loses them.

Harness limitation found: with `--rate`, `--long-every` is ignored (the producer uses `--work-ms` for every job), so
long-job tests must run without `--rate`. Two earlier Asynq runs with both flags were invalid for that purpose and are
kept in `results-asynq-smoke/term-long-g1-s*`, `pause40/` for the record. Not changed in the harness, to keep
earlier matrices comparable.

## 2026-11-28 — River v0.51.2 adapter (Postgres): smoke results (clean, at-least-once as expected)

New adapter `adapters/river` (Go 1.25, river v0.51.2 = latest, pgx v5). `--stuck-ms` → `JobTimeout` and
`RescueStuckJobsAfter`; 1 s retry policy (only other non-default). SIGTERM → `Stop` within grace, then `StopAndCancel`.

| run | lost | dup | notes |
|---|---|---|---|
| none (300) | 0 | 0 | |
| kill (600) | 0 | 5 | every duplicate's first END was 89–94 ms before its worker's SIGKILL: completion not yet persisted, job rescued and re-run (at-least-once; none unexplained) |
| term grace 5 s / broker-restart / partition 5 s (600 each) | 0 | 0 | |
| pause 15 s > stuck 10 s (600) | 0 | 0 | 1 `lease_overlap` (inherent) |
| term grace 1 s, 8 s jobs (200) | 0 | 0 | 4 cancelled at the deadline, all retried |

## 2026-11-28 — Oban 2.24.2 adapter (OSS, Postgres): smoke results (clean)

New adapter `adapters/oban` (Elixir 1.20.5 / OTP 29). `--stuck-ms` → `Oban.Plugins.Lifeline` `rescue_after`
(interval 1 s); backoff 1 s; SIGTERM → `init:stop`, Oban drains within `shutdown_grace_period`.

| run | lost | dup | notes |
|---|---|---|---|
| none (300) | 0 | 0 | |
| kill (600) | 0 | 0 | 8 rescued by Lifeline |
| term grace 5 s (600) | 0 | 0 | 0 redelivered; workers exit 40–256 ms after TERM (running jobs finish) |
| pause 15 s > rescue_after 10 s (600) | 0 | 8 | all `lease_overlap` (inherent), none unexplained |
| broker-restart / partition 5 s (600 each) | 0 | 0 | |
| term grace 1 s, 8 s jobs (200) | 0 | 0 | 4 jobs killed at the deadline (OSS leaves them `executing`), all rescued |

Adapter bugs found and fixed before these numbers (runs archived, not counted): `mix run` serialised workers on the
build lock (`results-oban-smoke-mixlock/`); stdout port closed with the first job process (`-portbug/`); Oban started
outside a supervision tree was killed ~50 ms after SIGTERM, ignoring the grace period, giving 4 false redeliveries
(`-nosup/`). Lesson for every adapter: check TERM→EXIT time against the grace period before trusting `term` numbers.

## 2026-11-28 — pg-boss 12.40.0 adapter (Postgres): smoke results (clean)

New adapter `adapters/pg-boss` (Node 22). `--stuck-ms` → queue `heartbeatSeconds` (min 10); supervise/monitor 1 s;
retryDelay 1 s. SIGTERM → `stop({ graceful: true, timeout: grace })`.

| run | lost | dup | notes |
|---|---|---|---|
| none (300) | 0 | 0 | |
| kill (600) | 0 | 0 | 8 retried after missed heartbeats |
| pause 15 s > heartbeat 10 s (600) | 0 | 4 | all `lease_overlap` (inherent) |
| broker-restart / partition 5 s (600 each) | 0 | 0 | |
| term grace 1 s, 400 jobs, every 4th 8 s | 0 | 0 | 8 aborted at the deadline (exit ~1.08 s after TERM), all retried |
| term grace 5 s, same jobs | 0 | 0 | 0 aborted; workers waited up to ~3.5 s for running jobs |

Adapter fix: pg-boss also aborts a job's `AbortSignal` after the handler returns, so the first long-job run logged a
CANCEL after every END (archived `term-long-g1-invalid/`); CANCEL is now logged only while the job runs. That run and
the 600-job term run also had no job in flight at any TERM (work done before the faults), so term is reported only
from the 400-job runs. Check for every adapter: at least one job must span a TERM, or the term run tests nothing.

## 2026-11-28 — D11: seeded-bug suite on BullMQ 6.7.10 (detection rate)

12 mutants, each one classic delivery bug in a private copy of BullMQ (`experiments/mutants/mutants.py`; every edit
must match exactly once, and the build asserts the file Node actually loads is patched). M10 is a control that only
changes requeue order. Each mutant and the unmodified reference ran the same 6 configs (none, kill, pause,
broker-restart, partition at 20 jobs/s; plus 200 jobs with every 4th 15 s > 10 s lock), seed 1. "Detected" = a signal
beyond the reference run: more lost, concurrent, unexplained or duplicate completions.

| mutant | bug | detected by |
|---|---|---|
| M02 | stalled job removed, never requeued | kill (3 lost) |
| M03 | stalled job requeued twice | kill (4 concurrent, 4 unexplained dup), pause |
| M04 | lock never renewed | long jobs (12 concurrent, 36 dup) |
| M05 | only first job's lock renewed | long jobs (15 concurrent, 35 dup) |
| M06 | fetch not recorded in active list | kill (7 lost) |
| M07 | stalled checker never runs | kill (8 lost) |
| M08 | lock TTL 1 ms | every config |
| M09 | bulk enqueue drops last job | every config (30 lost) |
| M11 | completion leaves job in active list | every config |
| M10 (control) | requeue order only | not detected (correct) |
| M01 | stalled check ignores live lock | not detected: equivalent while renewal works (`extendLock(s)` removes the job from the stalled set with `SREM`); 2 more long-job seeds queued |
| M12 | stall limit `>=` instead of `>` | inconclusive: its kill run had 0 redeliveries (no job in flight on a killed worker; reference had 4), so the code path was not exercised; 3 more kill seeds queued |

Detection so far: 9 of 11 non-control mutants (M01 likely equivalent, M12 pending), 0 false positives on the control.
Which fault finds what: kill finds stalled-path bugs, long jobs find lock-renewal bugs; partition and broker-restart
added no detection beyond the gross mutants in this suite.

Invalid first attempt (archived `results-mutants-invalid-esm-only/`): BullMQ has no `exports` map, so Node's ESM import
loads `dist/cjs`; the first build patched only `dist/esm`, and all mutants behaved like the reference.

## Harsh 20-seed bug hunt — triage notes (2026-11-29, in progress)
- **BullMQ "lost" 1–4 jobs in 7/20 runs: not a bug (documented policy).** All 9 lost ids are long jobs (id ≡ 29 mod 30,
  4000 ms). Each STARTed twice and never ENDed: a fault stalled it twice, which exceeds BullMQ's default
  maxStalledCount=1, so BullMQ moved it to `failed` ("job stalled more than allowable limit"; broker dump s7 shows
  `bull:chaos:failed` = 5). Checker TODO: classify "failed by documented stall/retry policy" separately from lost
  (needs per-queue terminal-state dump).
- **Celery reliable lost 4–7 jobs in 7/20 runs: matches the known kombu partition loss (kombu#2755, fix PR #2831).**
  Lost jobs never START, come in blocks of 3–4 (= concurrency 4) at the head of a batch, and every block's batch
  becomes visible exactly at a PARTITION_END (s7: 11.6 s/30.9 s; s14: 29.6/53.7; s16: 18.6; s3: 5.9). Consistent
  with messages popped onto a connection that is dead when the partition heals. Next: re-run 3 seeds with the
  PR #2831 branch (same A/B as before) to confirm the fix covers this mix.
- apalis (concurrent + unexplained dups): pending solo re-runs.
- **GoodJob: concurrent execution in 19/20 seeds — REPRODUCED standalone and root-caused (repros/goodjob-pg-restart).** 4/4 jobs double-run after one Postgres restart with 2 processes, all 3 lock strategies; patching `Process.inactive` to also require a stale heartbeat fixes skiplocked/hybrid (0/4 in 4 trials). Apparently unreported (experiments/feature-research.md part A). Original triage notes:
  s1: every overlap is a job that was running when Postgres restarted; a second worker started the same job
  0.2–0.6 s after BROKER_UP while the first run continued and ENDed. Likely mechanism: GoodJob's session-level
  advisory lock is dropped when the DB session dies, so the job looks unlocked and is re-claimed while the original
  process still executes it. River/Oban (row leases) show no concurrent runs under the same faults. Before reporting:
  check GoodJob docs/issues for this as documented behaviour, re-run alone, minimal repro (one long job + pg restart).
- **Solid Queue 1.7.2 (async supervisor): long jobs re-run concurrently after a Postgres restart — REPRODUCED standalone (repros/solidqueue-async-release): 4/5 trials, 15 s overlap, perfectly correlated with FinalizationError.**
  Restart-only runs (results-restart/, 10 restarts, 3 seeds): concurrent = 7/5/2. Every overlap is a long job still
  running on worker A while worker B starts it ~1.2 s after BROKER_UP; workers log
  `FinalizationError: Failed to finalize claim`. Source path: a job finishing during the outage cannot record its
  result → ClaimedExecution raises FinalizationError (UnrecoverableError) → worker `request_termination` → after
  shutdown_timeout the worker deregisters → `release_all_claimed_executions` releases claims of jobs its pool threads
  are still running → re-run elsewhere. Repro: 1 long job + 400 × 50 ms jobs on one async worker, one Postgres restart. Caveat: async mode only so far (fork mode crashes on macOS);
  in fork mode the process exits and kills the threads, so this may be async-specific.
- Oban: restart-only runs 0 concurrent in 3 seeds → its 6 post-restart overlaps in the harsh mix need mixed faults; lower priority.
- **arq, asynq: "concurrent" = 0–100 ms overlap at a TERM-deadline CANCEL** (job requeued at the deadline while the
  handler is still unwinding). Design behaviour; checker TODO: treat CANCEL as end-of-run with a small tolerance.
- **apalis-pg**: overlaps only around PAUSE/RESUME of the first worker (lease expiry while paused): design.
- **apalis-redis**: 1 overlap + 5 dup_unexplained with no fault on the first worker. Likely our setting: worker is
  orphaned after 2 missed heartbeats of STUCK/2 = 3 s; with 3 harness instances sharing CPU a live worker can miss
  them (same class as the 2 s-window artifact noted above). Kill-only confirmation (results-killonly/, 3 seeds): 0 unexplained, 0 concurrent; dup_complete 19/31/38 explained (acks lost on kill) → not a bug.
- **Dramatiq s8**: 3 jobs re-run ~10 s after completing on a live worker, right after another worker was killed.
  Kill-only confirmation (3 seeds): 0 lost, 0 dup, 0 concurrent → the s8 re-runs need the mixed faults/CPU contention; not reproduced, not reported.
- arq/asynq/dramatiq: isolated 1–2 lost or concurrent in a few seeds; triage after GoodJob.
- **D11 follow-up: M12 (stall-limit off-by-one) now detected** under kill s2–s4 (lost 5/12/12 vs REF 0/0/0).
  M01 stays undetected under long jobs s2–s3 (equivalent mutant: extendLock removes the job from the stalled set).
  D11 result: 10/11 mutants detected, 1 equivalent, control clean.

## Disclosures for the new adapters (non-default settings)
- Dramatiq: `maintenance_chance=1e6` (heartbeat/requeue maintenance on every poll instead of rare random). Without it
  recovery of a killed worker's jobs takes much longer than the run's drain window.
- Solid Queue: runs in `async` supervisor mode; `fork` mode segfaults libpq on macOS (local platform issue).
- Agenda: default `lockLimit` (0) is what is tested; `CHAOS_AGENDA_LOCKLIMIT=concurrency` is the control (agenda#1824).
- arq: `job_timeout = CHAOS_STUCK_MS`; no `in_progress_timeout` override (it created artificial duplicates).
- Resque: a ppid watcher kills forked workers when the parent is SIGKILLed (models a host crash).
- Huey and Resque are at-most-once by design; Graphile Worker holds a 4 h lock (killed jobs recover after 4 h, outside
  the run window); Faktory re-delivers after its reservation timeout (~105 s observed).

## Disk-full class (results-resource/disk, 7 Postgres queues × 5 seeds; 6 × 8 s fills in 60 s ≈ 80% full — extreme duty)
- No queue lost a job. River, Graphile Worker clean; pg-boss/GoodJob a few unexplained re-runs (likely finalize failures).
- Solid Queue: concurrent 2–4 in 4/5 seeds, 157 FinalizationError + PG::DiskFull — the #842 path triggered by disk
  full alone (no restart). Candidate follow-up comment on #842 (ask first).
- Oban: concurrent 1–4 in 5/5 seeds; long jobs re-run up to 6× (each ENDed); nothing in stderr. Candidate; re-running at
  realistic duty (results-resource/disk-mild: 2 × 5 s in 60 s) before any claim.
- apalis-pg: 77 worker exits "Failed to poll backend: ... No space left on device" — workers stop on a transient DB
  error instead of retrying (same family as apalis-redis#127). Concurrent = CANCEL-time overlaps.
- Disk-full at realistic duty (results-resource/disk-mild, 2 × 5 s fills in 60 s, 5 seeds):
  - Oban: 0 concurrent, 0 unexplained in 5/5 → the 80%-duty overlaps were an artifact of a nearly always full disk
    (completions couldn't be recorded). Not a bug; reported only as a stress result.
  - Solid Queue: s5 concurrent=4 with 10 FinalizationError + 25 PG::DiskFull → disk full alone triggers the #842 path
    at realistic duty (1/5 seeds). Overlapping jobs include short ones: any job running on the stopped worker is released.

## Poison-job class — crash smoke (results-poison/crash, 1 seed, 1 in 50 jobs kills its executing process)
| Queue | starts per poison job | worker exits | healthy jobs | verdict |
|---|---|---|---|---|
| BullMQ | 2 (exactly) | 12 | all done | bounded: maxStalledCount=1 → failed |
| Sidekiq OSS | 1 | 6 | 9 lost with it | documented: BasicFetch drops in-flight jobs of the crashed process |
| River | 7–9 (run ended first) | 37 | 9 unfinished at end | crash counted as attempt; needs longer run to see the max_attempts stop |
| Celery reliable | 3,358–4,643 | 0 (children respawn) | all done | documented: task_reject_on_worker_lost warns about message loops |
| GoodJob | 44–716 (2 ids reached) | 757 | 203 never ran | documented default: interrupted jobs retried without limit; opt-in InterruptErrors + retry_on bounds it. One poison job crash-loops the fleet and starves the queue. |
No new bug; strong documented-default comparison for the paper. Next: full poison run (crash + raise, 18 queues, longer drain).

## Poison (crash) full run, 2026-11-29 (19 configs x 3 seeds, 300 jobs, 6 poison ids, drain 150 s)
Poison job = crashes its worker process each time it runs. Healthy jobs not finished by run end, split into
never-started / started-but-no-END (killed alongside the poison job):
- 0 healthy unfinished: bullmq, celery, rq, resque (per-job process isolation or bounded retries).
- Collateral only, recovered within the library's recovery interval (most started <20 s before run end): oban,
  pg-boss, river, solid_queue, graphile-worker, arq, faktory, agenda, dramatiq, asynq, apalis-pg.
- asynq: some healthy jobs stuck 150-200 s. Standalone repro (repros/asynq-poison-orphan): recovery works
  (~66 s cycle = 30 s lease + 60 s recoverer), but the poison task is recovered in the same batch and crashes
  the process again, re-killing its siblings each cycle (MaxRetry 25). Shared-process behaviour, not a bug.
- Never-started healthy jobs: sidekiq 8-12 (BasicFetch drops fetched jobs on crash, documented), huey 3-5
  (no recovery, documented), good_job ~200 (unbounded interrupt retries, documented; see smoke),
  apalis-redis 8-16 (untriaged: fetched-but-never-started after crash?), apalis-pg 1-4 (untriaged).

## D10 triage (2026-11-29, complete: 253 runs)
- Documented: sidekiq kill/partition (BasicFetch), solid_queue kill (failed w/ ProcessPrunedError), huey (no recovery),
  graphile kill (4 h lock), resque restart/partition (worker exits on Redis error; unsupervised), pause lease overlaps
  (oban, pg-boss, river, dramatiq: pause 15 s > lease 10 s). good_job partition overlap: dev mode, discard.
- arq restart/partition: worker exits on Redis ConnectionError - known upstream (python-arq/arq#498 open, #435). Not ours.
- graphile-worker restart/partition: reported graphile/worker#662.
- graphile-worker term-long: NEW - jobs aborted by graceful shutdown stay locked (failJob not awaited); repro + fix
  in repros/graphile-shutdown (stock 4/4 locked in 4/4 trials, fixed 0/4). Draft upstream/graphile-worker-shutdown-issue.md.
- Remaining: dramatiq broker-restart lost 8 (1/3 runs), arq pause lost 8-12.

## D14 phase-triggered faults (2026-11-29, 171 runs, checker 0.5, results-d14/)
- Sidekiq term-start `concurrent=8` was a checker artifact: CANCEL did not end an execution interval, so a job
  Sidekiq had already interrupted counted as running until process EXIT (~0.5 s later). Fixed (CANCEL now ends the
  interval). Re-analysis of D10/poison/resource/triage/D14: no fail-class change except Sidekiq 8->0; D10 river pause
  lease_overlap 2->0.
- Agenda term-start dups/concurrent also occur with `--fault none` (control-none-s1: 60 dup_unexplained, 49 concurrent,
  400 jobs, 8 s long jobs). Same mechanism as agenda#1824, amplified by our lockLifetime 10 s (default 10 min). Not new.
- **apalis-postgres: live workers' running jobs re-run concurrently, no faults.** Heartbeat is only sent from
  `Persisted::poll_ready` (apalis-core src/backend/persistence/mod.rs), so `apalis.workers.last_seen` goes stale on
  busy/idle-waiting live workers (sampled up to 140 s with a 30 s interval; 538 s at defaults), then
  `reenqueue_orphaned` hands their Running jobs to other workers.
  - 60 s orphan, 70 s jobs, apalis 1.2.0: 12/30 long jobs dup_unexplained, all 3 seeds (control-none-long70-s{1,2,3}).
  - Same on apalis 1.3.0 (released 2026-11-28): 9/30 (control-none-long70-v130-s1).
  - **Defaults** (30 s x 10 = 300 s), apalis 1.3.0 + apalis-postgres 1.2.0, 12 jobs of 360 s:
    jobs 0-3 started on w0.1 at t=0, re-started on w1.1/w2.1 at t=300.1 s while w0.1 was still running them, w0.1
    finished them at 360 s; 0 and 3 ran a third time at 600 s. concurrent=10, dup_unexplained=6
    (control-defaults-long360-v130-s1). w2.1 started nothing until t=300 s despite free slots.
  - With 60 s orphan and 8 s jobs: clean (control-none-stuck60-s1). Upstream main: persistence/mod.rs unchanged since
    2026-09-15 (6fa9da1). Closest issue apalis#530 (0.7, blocking handler); ours is async `tokio::time::sleep`.
  - Correction (same day): the earlier apalis matrix cells use 300 ms jobs, well under the orphan timeout, and are
    not affected. Of 54 older apalis runs, the only unexplained dups/overlaps are 5 harsh-mix runs and 1 disk-full run,
    all with 4 s long jobs and a 6 s orphan timeout; labelled "likely #832, not separated" in GUARANTEES.
  - Reported as apalis-dev/apalis#832 (2026-11-29).
  - Checker 0.6: CANCEL ends an execution interval (Sidekiq term-start fix above).
  - **Standalone repro (repros/apalis-pg-heartbeat, no harness code, default Config, apalis 1.3.0):** 3 worker
    processes x concurrency 4, 12 tasks of 360 s. t=0 A starts 0-3, B 10-11 (4-9 pending despite free slots);
    t=300 B starts 1,2 and C starts 0 while A still runs them; t=360 A finishes 0-3 and starts 5 (running on C)
    and B starts 4 the same moment A does. A's last_seen age climbed to 287 s; after t=300 another worker went stale
    up to 212 s (runs/3w-12t/hb.txt). One run with 2 workers x 4 tasks (all on A): no re-run (runs/2w-4t).

**2026-12-06: Celery loses jobs on graceful shutdown with default acks (term fault)**
`queue-chaos check celery --faults kill,term --quick` in CI (ubuntu-latest, Celery 5.6.3, kombu 5.6.2, Redis,
grace 1 s, seed 1), on biplabku/queue-chaos-demo: defaults (`task_acks_late=False`) lost 2 of 100 on term
(run 47689310870); with `task_acks_late=True` and `task_reject_on_worker_lost=True`, 0 of 100 (fix-acks branch).
Mechanism: tasks still running when the grace period expires get SIGKILL; under early ack they were already acked.
One seed per config; the same mechanism as the kill result of 2026-11-25. Not a Celery bug: documented ack semantics.
