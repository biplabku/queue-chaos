#!/bin/bash
# Targeted: Postgres restarts only, harness load (rate 30, long jobs), for queues that showed overlaps after BROKER_UP.
cd "$(dirname "$0")/.."; export QC_INSTANCE=2; S=results-restart/summary.txt
R="--fault broker-restart --faults 10 --fault-window 60 --rate 30 --stuck-ms 6000 --long-every 30 --long-ms 4000 --drain 120 --supervise --backend postgres"
for q in oban solid_queue; do for sd in 1 2 3; do D=results-restart/$q/s$sd; mkdir -p $D
  echo "$q s$sd $(python3 chaos.py --adapter adapters/$q/adapter $R --seed $sd --out $D 2>&1 | grep -o 'jobs=.*')" >> $S; done; done
