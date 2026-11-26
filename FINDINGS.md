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
Stress test (kill every 0.2 s, 100 jobs/s, 2 × 120 s per version):

| version | jobs | kills | lost | orphaned job hashes at end |
|---|---|---|---|---|
| asyncq 0.2.0 | 24,000 | 1,200 | **23** | 186, 214 |
| claim-only fix | 24,000 | 1,200 | 12 | 43, 40 |
| asyncq 0.2.1 (all transitions atomic) | 23,900 | 1,200 | **0** | 0, 0 |

**BullMQ 6.7.10 adapter added** (Redis; `maxStalledCount` left at default 1). Smoke runs only so far; results come
from the v0.3 matrix.
