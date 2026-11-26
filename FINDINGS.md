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
| apalis-redis: the opt-in fix, `Monitor::should_restart`, restarts the worker under the same name; `register_worker.lua` rejects it ("worker is still active within threshold") for ~30 s, and restarts have no backoff | 95,688 failed restarts in ~25 s; Redis 14,281 ops/s vs 18 steady; worker CPU 34% | Not yet reported upstream |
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
