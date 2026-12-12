# Checks for the graphile/worker#662 PR (2026-12-11)

Run against graphile/worker main (097ea49) and the PR branch (retry-on-db-restart), built from source.

- restart-main-vs-fix.txt: queue-chaos broker-restart cell (3 workers x concurrency 4, 600 jobs at 20/s,
  3 Postgres restarts in 30 s, 150 s drain), seeds 1-5. main: all workers exited in 3/5 runs (156, 520, 415
  jobs never ran). Branch: 0/5, 0 lost. No duplicate or concurrent runs in any run.
- commit-drop-noguard-vs-fix.jsonl.txt: ../../graphile-commit-drop/run.mjs (20 jobs, attempt-2 work 15 s,
  concurrency 40), 3 trials each. "noguard" is the branch with the failJob attempts guard removed:
  stale replays hit the re-locked attempt 13, 14, 10 / 20. Branch: 0.
