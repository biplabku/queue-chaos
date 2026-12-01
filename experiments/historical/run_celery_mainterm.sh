#!/bin/bash
# D12 #6 rerun: SIGTERM to the Celery main process only (no group TERM killing pool children mid-task).
cd "$(dirname "$0")/../.."
W=experiments/historical/work; OUT=results-historical; S=$OUT/summary-mainterm.txt
R="--rate 20 --faults 3 --workers 3 --concurrency 4 --stuck-ms 10000 --pause-s 15 --fault-window 30 --drain 90"
for v in 5.4.0 main; do for s in 1 2 3; do D=$OUT/celery-$v-mainterm-g10-s$s; mkdir -p $D
  echo "celery-$v-mainterm-g10-s$s $(CHAOS_MODE=reliable python3 chaos.py --adapter $W/celery-$v/adapter $R --fault term --term-scope main --grace-s 10 --seed $s --out $D 2>&1 | grep -o 'jobs=.*')" >> $S; done; done
