#!/bin/sh
# Row 18 triage (2026-12-06), D12b-results flag 5. Cause found in worker stderr: kombu 5.7.0 Channel.close ->
# restore_unacked_once -> _connparams on detached transport -> AttributeError -> worker exits (known: celery#11054,
# fixed by kombu PR #2839 @5cd5ab1, unreleased). Runs: unpatched 5.7.0 seeds 4-6; 5.7.0 + kombu@5cd5ab1 none + seeds 1-6.
export QC_INSTANCE=4
cd "$(dirname "$0")/../.."
W=experiments/historical/work; OUT=results-d12b-rerun; S=$OUT/summary-row18-triage.txt
R="--rate 20 --faults 3 --workers 3 --concurrency 4 --stuck-ms 10000 --pause-s 15 --fault-window 30 --drain 90"
run() { tag=$1; d=$2; shift 2; D=$OUT/$tag; mkdir -p $D
  r=$(env CHAOS_MODE=reliable python3 chaos.py --adapter $W/$d/adapter --backend redis $R "$@" --out $D 2>&1 | grep -o 'jobs=.*')
  echo "$tag $r" >> $S; }
for s in 4 5 6; do run row18-fixed-s$s celery-5.7.0 --fault broker-restart --seed $s; done
run row18-kombufix-none celery-5.7.0-kombufix --fault none --seed 1
for s in 1 2 3 4 5 6; do run row18-kombufix-s$s celery-5.7.0-kombufix --fault broker-restart --seed $s; done
echo DONE >> $S
