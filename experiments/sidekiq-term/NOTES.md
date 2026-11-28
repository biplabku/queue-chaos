# Sidekiq 8.1.7 (OSS) — candidate job loss on graceful shutdown (2026-11-28). NOT CONFIRMED; do not publish.

Setup: Ruby 4.0.10, redis 7 (docker), 3 workers x concurrency 4, 600 jobs @20/s, 3 SIGTERMs, --grace-s → sidekiq -t.
Results (lost jobs per 600; fixed adapter):
- term grace 1 s: seeds 1..4 → 1,0,1,1 (+ traced reruns: s4 1, s1 1 under MONITOR; s3,s5,s6 0)
- term grace 5 s: seeds 1..3 → 0,0,0
- kill: 3 (expected: BasicFetch removes job on BRPOP; Sidekiq docs say in-flight jobs lost on crash; reliable fetch = Pro)
- partition: 24 (untriaged; likely BRPOP reply lost on dropped connection = same at-most-once fetch; check before labeling)
Always the TERM that hits a BUSY worker (Sidekiq waits until deadline -> hard_shutdown). Lost job never STARTs.

Trace (results-sidekiq-trace/mon-s1-9925, CHAOS_TRACE=1 + redis MONITOR):
- job 543 enqueued via bulk LPUSH (540..559) at 645.618, 0.62 s after TERM to w1.2 (645.001); w1.2 EXIT 646.030
- every neighbour (540-542, 544-548) has a FETCH line; 543 has none in any worker; no RPUSH (requeue) of 543
- 4 connections blocked in BRPOP (issued 644.2–644.93, before TERM) never send another command -> process exits
- Hypothesis: Redis delivered 543 to a blocked BRPOP of the shutting-down process; thread never returned it to
  Processor#fetch (which would requeue since @done) before hard_shutdown/exit. Exact thread not proven.
Standalone repro (repros/sidekiq-term-loss, 1 process, single pushes after TERM): 0 lost / 10 trials -> NOT reproduced.
NEXT: make standalone repro match harness (bulk push ~0.6 s after TERM, 2+ processes, busy job); CLIENT SETNAME per
process to map connections; only then search issues again + draft report (user approval).
Contaminated: results-sidekiq-trace-mixed/ (stderr shared across seeds — ignore).

## UPDATE 2026-11-28 ~08:45 PST — CONFIRMED (bounded): see repros/sidekiq-term-loss/README.md
Deterministic with -t 1 or 2 (6/6 lose the interrupted job, no other traffic); 0/6 at -t 3; 0/16 at -t 3,5 with traffic.
Harness losses explained: --grace-s 1 -> sidekiq -t 1. Severity: only shutdown timeouts <= 2 s (default 25).
Upstream: no existing issue found (searched; #7117 is a different Pro pool issue, closed). Draft: upstream/sidekiq-issue-short-timeout-loss.md
Matrix: run Sidekiq term at realistic grace (>=5 s) for headline; report -t<=2 separately as the finding.
