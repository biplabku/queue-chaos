# Option 1 feasibility gate: phase-timed faults on D12b misses (pre-registered 2026-12-06, before any run)

Question: do faults fired at a job's state transitions detect historical bugs that random-time faults missed?
If yes, queue-chaos v2 (trace/phase-guided fault scheduling) is worth a paper. If not, drop it.

## Rows
D12b rows not detected by random faults (D12b-results.md after the 12-06 reruns): 2, 3, 4, 5, 6, 7, 9, 10, 11, 13, 14,
15, 17, 18, 20, 21, 22, 23 (18 rows).
- In the gate: rows whose trigger is kill, term or pause, since `--phase` only fires those: **2, 3, 4, 6, 7, 9, 10,
  14, 15, 20, 22 (11 rows)**.
- Out of the gate (needs wire-level phase faults, i.e. the v2 work itself): 5, 11, 13, 17, 18, 21, 23. Reported as
  "not testable by current phase mode", not as misses.
- Agenda rows 2, 3, 4 run on the PR #1825 backport (work/agenda-<v>-pr1825, both versions) to remove the no-fault
  duplicate confound (agenda #1824, D12b flag 2). The target bugs (#1778 stop() unlock, #1817 drain locks, row 3's
  kill bug) do not touch the lock refresh at start.

## Runs
Per row, per version (buggy, fixed): the row's own trigger fault with `--phase start` and `--phase end`, seeds 1-3,
all other settings exactly as run_d12b.sh (same env, same EXTRA flags, keycheck where the row has it).
12 runs per row, 132 runs. Two lanes in parallel (QC_INSTANCE 9 and 10), whole batch under caffeinate -is.
Output results-phase-gate/. Every run must pass tools/sleepcheck.py; a flagged run is rerun, never scored.

## Scoring
Same classification as D12b-results.md ("How a row is classified"), using the phase runs only:
Detected / Detected (weak: buggy signal <= 3 events) / Buggy-only other symptom / Not distinguished / Missed.

## Gate
**GO for v2 if >= 3 of the 11 rows become Detected (clear, not weak).** Weak detections are listed but do not count.
1-2 clear: NO-GO as a standalone paper; fold the result into the paper revision as a short phase-mode finding.
0: NO-GO.
No threshold change after seeing results.
