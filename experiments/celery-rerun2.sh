#!/bin/bash
# D12 Celery #3802 rerun #2 (rerun #1 invalid: kombu 5.7.0 needs redis-py>=6.1, venvs had 5.0.8). Runs on instance 2 after its harsh seeds finish.
cd "$(dirname "$0")/.."
while pgrep -f 'run_harsh.sh 14 20' >/dev/null; do sleep 60; done
for v in 5.4.0 main; do for sd in 1 2 3; do D=results-historical/celery-$v-term-g10-s$sd
  [ -d $D ] && mv $D results-historical/celery-invalid-redispy-$v-s$sd; done; done
W12=experiments/historical/work; R12="--rate 20 --faults 3 --workers 3 --concurrency 4 --stuck-ms 10000 --pause-s 15 --fault-window 30 --drain 90"
export QC_INSTANCE=2
for v in 5.4.0 main; do for sd in 1 2 3; do D=results-historical/celery-$v-term-g10-s$sd; mkdir -p $D
  echo "celery-$v-term-g10-s$sd rerun2 $(CHAOS_MODE=reliable python3 chaos.py --adapter $W12/celery-$v/adapter $R12 --fault term --grace-s 10 --seed $sd --out $D 2>&1 | grep -o 'jobs=.*')" >> results-historical/summary.txt; done; done
