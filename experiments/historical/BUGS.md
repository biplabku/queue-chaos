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
