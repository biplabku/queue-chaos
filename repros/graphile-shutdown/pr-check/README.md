# Checks for the graphile/worker#663 PR (2026-12-11)

run.sh (../run.sh) against graphile/worker main (097ea49) and the PR branch (fix-shutdown-outcomes), built
from source; 4 trials each. 4 jobs that reject on abort, SIGTERM 2 s after they start, grace 1 s.

main: 4/4 jobs still locked after shutdown in every trial; a second worker left them all (stale-lock sweep).
Branch: 0/4 locked, last_error 'aborted', and the second worker ran all 4 in every trial.
