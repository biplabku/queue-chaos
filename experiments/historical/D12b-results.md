# D12b results: replay of the 24 frozen historical bugs

Run: `experiments/historical/run_d12b.sh`, finished 2026-12-05, instance 3. Raw lines: `results-d12b/summary.txt` (193 lines).
Reruns of rows that failed for harness reasons (2026-12-05): `run_d12b_rerun.sh` -> `results-d12b-rerun/summary.txt`
(rows 8, 20 both sides; 21 fixed side) and `run_d12b_rerun2.sh` -> `results-d12b-rerun/summary2.txt` (rows 16, 18 fixed side).
The original failed runs stay in `results-d12b/` unchanged.
Rows and selection rule: `D12b-candidates.md`, `BUGS.md` section "D12b extension corpus" (frozen before the first run).
Settings for every row: rate 20, 3 faults in a 30 s window, 3 workers x concurrency 4, 10 s lease (`--stuck-ms 10000`),
drain 90 s. Per version: 1 no-fault run + 3 seeds with the row's trigger. Load rows: 1,200 jobs at 40/s, no fault.
Term rows add grace 2 s and 8 s long jobs every 4th job.

## How a row is classified (applied after the run, stated here before reading the table)

- **Detected**: the buggy version shows the documented symptom class, and the fixed version does not, at the same settings.
  **Weak** if the buggy signal is 3 events or fewer in total.
- **Buggy-only, other symptom**: only the buggy version is anomalous, but not with the documented symptom.
- **Not distinguished**: both versions show the anomaly at a similar level, so the replay cannot tell them apart.
- **Missed**: the buggy version shows no anomaly.
- **Not run / incomplete**: no valid result for one or both versions (cause given).

## Summary (after reruns)

| Outcome | Rows | Count |
|---|---|---|
| Detected | 1, 8, 16, 19 | 4 |
| Detected (weak) | 12, 24 | 2 |
| Buggy-only, other symptom | 3, 14 | 2 |
| Not distinguished | 7, 9, 13, 15, 22 | 5 |
| Missed | 2, 4, 5, 6, 10, 11, 18, 20, 21, 23 | 10 |
| Not replayed separately | 17 (same versions, trigger and settings as row 16; row 16's runs show loss, not row 17's "stuck" symptom) | 1 |
| **Total** | | **24** |

Detected: 6 of 24 (4 clear, 2 weak); 6 of 23 rows replayed on their own. (Was 7/24 before the 2026-12-06 host-sleep
reruns: row 14's losses came from a host sleep; see flag 4.)

## Per row

Notation: `b0` buggy no-fault, `bF` buggy 3 fault seeds summed, `f0`/`fF` fixed. `keyov` = per-key overlaps from
`tools/keycheck.py` (concurrency-limit rows only). Counts are summed over the runs.

| # | Library, bug | Trigger, symptom | Buggy | Fixed | Outcome |
|---|---|---|---|---|---|
| 1 | graphile-worker #621 localQueue batch runs same-queue jobs at once | load, concurrent | keyov b0 406, bF 3,510 (1,169-1,171 per seed) | keyov 0 in all 4 runs; lost 4+4 in s2, s3 | **Detected** |
| 2 | agenda #1778 stop() unlocks a running job | term, concurrent | b0 dup 19 conc 11; bF dup 23 conc 16 | f0 dup 24 conc 9; fF dup 63 conc 51 | **Missed** with PR #1825 applied (dups were #1824; flag 2) |
| 3 | agenda #1749 crashed worker's recurring job starved | kill, stuck | dup 8 (s2 only), no stuck | clean | Buggy-only, other symptom |
| 4 | agenda #1817 drain() leaves prefetched jobs locked | term, stuck | b0 dup 40 conc 20; bF dup 46 conc 39 | f0 dup 14; fF dup 50 conc 40 | **Missed** with PR #1825 applied (dups were #1824; flag 2) |
| 5 | solid_queue #748 claimed execution stuck on DB error | broker-restart, stuck | clean | clean | Missed |
| 6 | solid_queue #755 TERM during boot lost | term, stuck | conc 3 | conc 8 | Missed (no stuck; overlap in both) |
| 7 | solid_queue PR #761 concurrency lock leak, duplicates | kill, dup | lost 3/21/430, no dup | f0 lost 88 (200 jobs), fF lost 68/4/1 | Not distinguished (loss in both, no dup) |
| 8 | solid_queue #546 concurrency limit not reset after kill | kill, stuck | rerun: lost 576/166/420 (blocked jobs never ran; keycheck runs 28/436/184 of 600) | rerun: lost 1/4/1 | **Detected** (rerun; first run segfaulted, see Fixes) |
| 9 | solid_queue #827 job outliving its lock frees its replacement's | pause, concurrent | keyov 9 | keyov 6, lease_overlap 1 | Not distinguished |
| 10 | solid_queue PR #815 async shutdown timeout loses in-flight jobs | term, lost | no loss (conc 8) | no loss (conc 5) | Missed |
| 11 | solid_queue PR #712 enqueue/unblock race | load, stuck | clean | clean | Missed |
| 12 | good_job #1843 perform_limit 1 lets two run | load, concurrent | keyov 1+0+1 = 2 | keyov 0; s3 rerun 12-06 clean (1200 jobs, keyov 0) | **Detected (weak)** |
| 13 | resque #1883 heartbeat dies on Redis error | broker-restart, stuck | lost 260, exits 7 | lost 347, exits 6 | Not distinguished |
| 14 | pg-boss PR #953 handler registered after stop() | term, lost | b0/s1/s2 rerun 12-06 (sleep-free): 0 lost; s3: dup 2, conc 3 | clean in all 4 runs | **Buggy-only, other symptom** (old lost 17+22 were host-sleep artifacts) |
| 15 | rq #2533 scheduler worker loses BLPOP reply after TERM | term, lost | lost 74 / 205 | lost 71 / 201 | Not distinguished (known RQ term loss in both) |
| 16 | kombu PR #2767 unacked message dropped on restore error | partition, lost | lost 528/428/3, exits 6 | rerun2: lost 3/3/3, no exits | **Detected** (confound: fixed side uses redis-py 6.4, buggy 5.0.8) |
| 17 | kombu #2756 dropped BRPOP never detected | partition, stuck | shares row 16 | shares row 16 | Not replayed separately |
| 18 | celery PR #10345 reconnect clears reserved requests | broker-restart, concurrent | clean | rerun2: lost 60/0/520, exits 3/2/3 | Missed (buggy clean); **fixed version loses jobs**, see flag 5 |
| 19 | celery PR #10151 no reconnect after Redis failover | broker-restart, stuck | lost 240 (s2), exits 2/3/1 | clean in all 4 runs | **Detected** |
| 20 | arq PR #370 worker stuck terminating | term, stuck | rerun: clean (600/600 x4) | rerun: clean (600/600 x4) | Missed |
| 21 | apalis PR #492 Redis restart breaks fetch_next | broker-restart, stuck | clean | rerun: clean (600/600 x4) | Missed |
| 22 | oban v2.24.1 old executor's ack overwrites newer | pause, other | lease_overlap 20 | lease_overlap 26 | Not distinguished |
| 23 | oban #1499 producers don't resubscribe after Postgres restart | broker-restart, stuck | clean | clean | Missed |
| 24 | sidekiq #6379 two capsules run long jobs in parallel at shutdown | term, concurrent | conc 1 (s1); s2/s3 rerun 12-06: clean | clean in all 4 runs | **Detected (weak)** (1 event) |

## Data-quality flags (must be resolved before any number goes in the paper)

1. **Short runs.** Several runs enqueued fewer jobs than planned: row 7 f0 200 and fF s1 160, row 12 fF s3 440,
   row 14 b0 260 and bF s1/s2 180, row 24 bF s2 60 and s3 180. Not a counting error: the producer enqueues for a fixed
   30 s window and spawns the adapter per batch, so slow enqueue calls mean fewer batches; loss is counted against jobs
   actually enqueued, and none of these runs logged an enqueue retry. **Resolved 2026-12-06: host sleep** (flag 4). All short runs
   overlapped a Mac sleep; sleep-free reruns enqueue the full 600 (row 14 detection lost, row 24 stays weak).
2. **Agenda no-fault duplicates (rows 2, 4).** Both versions duplicate jobs with no fault injected. Likely cause
   (not verified): agenda #1824 itself. The term rows use 8 s long jobs with a 10 s lease, so jobs that wait in the
   local queue are re-locked and run twice. If so, rows 2 and 4 can be re-run with agenda PR #1825 applied to both
   versions, or with a longer lock lifetime.
   **Resolved 2026-12-06: confirmed agenda #1824.** PR #1825 backported to 6.2.5-6.2.8 (patch_pr1825.py): rows 2 and 4,
   both versions, none + s1-s3 = 16 runs, 9,600 jobs: 0 dup, 0 concurrent, 0 lost (was 284 unexplained dups, 214
   concurrent). results-d12b-agenda-pr1825/, sleepcheck clean. With the confound removed the buggy versions show no
   anomaly either: rows 2 and 4 become **Missed** (were Not distinguished).
3. **graphile-worker 0.18.0 lost 8 jobs under plain load (row 1, s2 and s3).** No fault was injected. Triage before
   reporting; could be a drain artifact (drain 90 s).
   **Resolved 2026-12-06: drain artifact.** The 4 lost per run were the last 4 jobs, started 0.19 s before the
   120 s (fault window + drain) deadline. With 4 keys at concurrency 1 and 300 ms jobs, 0.18.0 (which honors the limit)
   needs ~100+ s; 0.17.3 ignores it and finishes early. Rerun s2/s3 with --drain 180: 1200/1200, 0 lost, 0 overlaps
   (results-d12b-graphile-triage/). Row 1 verdict unchanged (Detected).
4. **Row 7 fixed no-fault run lost 88 of 200 jobs.** A loss with no fault points to the harness or adapter, not the library.
   **Resolved 2026-12-06: host sleep.** Job 100 started, then the Mac slept 13:59:40-14:15:32 (pmset log); the run's
   950 s gap matches, and the drain clock ran out right after wake (84 jobs still blocked behind semaphores, none
   deleted). Run invalid. `tools/sleepcheck.py results*` flags 37 of 523 checkable runs (2,479 older runs predate the
   pmset log): 18 D12b runs (rows 7, 12, 13, 14, 16, 24, incl. row 7 fixed s1 and row 13/14 runs behind flag 1's slow
   enqueues), river 0.48.0 pause s5/s6 (historical-ext), rq kill s8-s10 (W2, in the paper), and 15 search runs. Affected
   D12b rows must be rerun under `caffeinate -is` before any of their verdicts are used.
5. **Row 18: celery 5.7.0 (fixed side) lost 60 and 520 jobs under broker restart; 5.6.3 lost none.** Either a
   regression in celery 5.7.0 / kombu 5.7.0, or redis-py 6.4 (required by kombu 5.7, upgraded only on the fixed side).
   Triage: re-run 5.6.3 with redis-py 6.4, and 5.7.0 with seeds 4-6. Possible upstream report only after triage, and
   only with the author's approval.
   **Cause found 2026-12-06 (worker stderr, rerun2 s3):** on broker reset, kombu 5.7.0 `Channel.close()` ->
   `restore_unacked_once()` -> `_connparams()` on a detached transport (`connection.client` is None) ->
   `AttributeError: 'NoneType' object has no attribute 'hostname'` -> celery logs "Unrecoverable error", worker exits.
   The jobs are not deleted: 520 messages were still in the redis `celery` list after the s3 run, so "lost" here means
   "never processed, because every worker died". Known upstream: celery#11054 (closed 2026-11-19), fixed by kombu
   PR #2839 (merged @5cd5ab1, not in any release as of 2026-12-06). No new report needed. Redis-py is not involved
   (crash path is kombu-only), so the 5.6.3+redis-py 6.4 run was dropped. Validation: `run_row18_triage.sh`
   (5.7.0 seeds 4-6; 5.7.0 + kombu@5cd5ab1 none + seeds 1-6), results in `results-d12b-rerun/summary-row18-triage.txt`.
   **Validated 2026-12-06:** unpatched 5.7.0 s4-s6 lost 0/260/0, worker exits 2/3/0 (3 of 6 seeds lose jobs overall).
   With kombu@5cd5ab1: no-fault 600/600 and s1-s6 600/600 each, 0 lost, 0 worker exits (3,600 jobs). sleepcheck clean.
   Row 18 verdict: the harness detected celery#11054 (a real 5.7.0 regression, found blind) and the upstream fix removes it.
   It is NOT the PR #10345 bug the row targeted; keep row 18 as "missed target, found other known bug".

## Harness fixes applied for the reruns (2026-12-05)

| Row | Cause | Fix |
|---|---|---|
| 8 | solid_queue 1.1.x has no async mode, forks workers; libpq segfaults after fork on macOS (GSS) | `PGGSSENCMODE=disable OBJC_DISABLE_INITIALIZE_FORK_SAFETY=YES` in work/solid_queue-1.1.{4,5}/adapter |
| 16, 18 | fixed venvs lacked `packaging`; kombu 5.7 needs redis-py >= 6.1 | `pip install packaging "redis>=6.1,<7"` (redis-py 6.4.0) in the two fixed venvs only |
| 20 | adapter called `pool.aclose()`, missing in the pinned redis 4.6 client: every enqueue inserted jobs, then exited non-zero, so the producer logged `ENQ_RETRY` and the checker saw 0 jobs | use `close()` when `aclose()` is missing (both arq work dirs) |
| 21 | work/apalis-0.6.4 had no `adapter` wrapper | copied from apalis-0.6.3 |

## What this means for the paper

- The paper reports 2 of 6 historical bugs detected (D12). D12b adds 24 rows: 6 detected (4 clear, 2 weak; was 7 before the 12-06 sleep reruns), 10 missed,
  5 not distinguished, 2 other symptom, 1 not replayed separately. Detection power on real bugs stays modest; this
  supports the paper's stated limitation and gives a much larger, pre-registered base for it.
- Clear detections: graphile-worker (concurrency limit under load), solid_queue #546 (concurrency lock not reset after
  kill), pg-boss (shutdown loss), kombu (unacked message dropped on partition) and celery (no reconnect after failover).
  Most misses are "stuck" bugs that need a specific internal state the generic faults rarely produce.
- Before any D12b number goes in the paper: resolve flags 1-5 (short runs, agenda no-fault duplicates, graphile and
  solid_queue no-fault losses, row 18 fixed-side loss) and state the row 16/18 redis-py confound.
