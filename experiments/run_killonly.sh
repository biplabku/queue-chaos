#!/bin/bash
# Kill-only confirmation for dup_unexplained in dramatiq / apalis-redis (harsh mix flagged them). Instance 2.
cd "$(dirname "$0")/.."; export QC_INSTANCE=2; S=results-killonly/summary.txt
K="--fault kill --faults 10 --fault-window 60 --rate 30 --stuck-ms 6000 --long-every 30 --long-ms 4000 --drain 180 --supervise"
for sd in 1 2 3; do D=results-killonly/dramatiq/s$sd; mkdir -p $D
  echo "dramatiq s$sd $(python3 chaos.py --adapter adapters/dramatiq/adapter $K --seed $sd --out $D 2>&1 | grep -o 'jobs=.*')" >> $S; done
for sd in 1 2 3; do D=results-killonly/apalis-redis/s$sd; mkdir -p $D
  echo "apalis-redis s$sd $(python3 chaos.py --adapter adapters/apalis/target/release/chaos-adapter-apalis $K --seed $sd --out $D 2>&1 | grep -o 'jobs=.*')" >> $S; done
