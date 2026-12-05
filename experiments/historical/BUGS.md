# D12 historical bug corpus (2026-11-28)

Selection rule (fixed before any run): search each adapted queue's changelog and closed issues for delivery bugs
(lost / duplicate / stuck / not resumed) that have a known fixed version; keep every candidate whose symptom the
harness can observe (an execution history: never run, run twice, overlapping runs) under one of its faults; run
buggy vs fixed version with identical settings; report every outcome, including misses.

| # | queue / bug | buggy → fixed | fault | expected symptom on buggy version |
|---|---|---|---|---|
| 1 | BullMQ #4586 worker parked in "reconnecting" forever | 6.3.2 → 6.3.3 | partition 15 s (> 5 s blocking timeout), broker-restart | worker stops consuming → lost |
| 2 | BullMQ #4479 worker silently stops after connection reset | 6.0.6 → 6.0.7 | broker-restart, partition 15 s | lost |
| 3 | River JobRescuer overwrote jobs that completed after being rescued | 0.47.0 → 0.48.0 | pause 15 s > stuck 10 s | extra execution after completion |
| 4 | GoodJob #1887 claim left after failed completion write | 4.23.0 → 4.23.1 | broker-restart (+ DB state: claimed, unfinished rows) | job stuck claimed (may not show in histories) |
| 5 | kombu #305 BRPOP pop not atomic with unacked write | main@7b36dbf → PR #2831 | partition | lost (measured 2026-11-27: 9/1800 vs 0/1800) |
| 6 | Celery #3802 task handed to a pool child as warm shutdown starts runs, is never acked, runs again | 5.4.0 → main@97f05d7 (PR #11076), both py3.12 + kombu 5.7.0 | term, grace 10 s, `acks_late` | duplicate execution |

Rejected (not harness-observable or needs features the adapters do not use): BullMQ dedup/flow fixes (#4311 etc.),
Sidekiq #4141 (needs failing jobs during an outage), RQ 3.0 scheduler-shutdown fix (needs scheduler; may add),
RQ 2.0 abandoned-not-enqueued (kill/pause hit only the RQ parent, not the work-horse; harness limitation),
pg-boss #925 (stale complete settles newer attempt: commit-level, histories identical), River 0.51.1 notifier
reconnect (fetch falls back to polling; latency only), Asynq 0.13.1 (forced-shutdown timing, requeued either way).

Also measured (open, not a fixed bug): RQ multi-queue dequeue (rq#1716, #2079): 1 queue (LMOVE + intermediate queue) vs 2 queues (BLPOP), partition/kill/term.

## D12b extension corpus — selection rule fixed 2026-12-05, before any search or run
Scope: the 18 study libraries (BullMQ, Graphile Worker, pg-boss, Agenda, Celery+kombu, RQ, arq, Dramatiq, Huey,
Sidekiq, Resque, GoodJob, Solid Queue, Faktory, Asynq, River, Oban, apalis). Source: each project's own repo
(CHANGELOG/release notes + closed issues/PRs), fixes released 2023-01-01..2026-12-05.
Include every bug that (1) was fixed in a released version (fixed version known, buggy version = the release
before), (2) has a delivery symptom: job lost, run twice, run concurrently, stuck/never run, worker stops
consuming, and (3) has a trigger the harness can produce: kill, term, pause, broker/DB restart, partition,
disk full, clock skew/jump, a held broker command, or plain load. Exclude only features the adapters do not use
(flows, batches, rate limiting, UI) and fixes with no buggy release. Already in D12 (#1-6) are not repeated.
Every included bug is replayed (buggy vs fixed, same settings, >= 3 seeds per version) and every outcome is
reported, including misses and bugs we could not build. The candidate list is frozen in D12b-candidates.md
before the first replay run.

D12 extension runs (2026-12-05): river-0.48.0-pause-s6 lost 305 with late_max_s=766 (longer than the run) and s7
printed no result under 4 parallel instances: harness artifact; both re-run alone on instance 1 and clean (rerun2).
