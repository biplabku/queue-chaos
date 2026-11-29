#!/bin/bash
# Disk-full at realistic duty (2 x 5 s in 60 s) for queues with anomalies under the 80%-duty run. Instance 1.
cd "$(dirname "$0")/.."; export QC_INSTANCE=1; OUT=results-resource/disk-mild; mkdir -p $OUT; S=$OUT/summary.txt
K="--backend postgres --disk-mb 256 --diskfull-s 5 --fault diskfull --faults 2 --fault-window 60 --rate 20 --stuck-ms 6000 --long-every 30 --long-ms 4000 --drain 180 --supervise"
for q in oban solid_queue; do for sd in 1 2 3 4 5; do D=$OUT/$q/s$sd; mkdir -p $D
  echo "$q s$sd $(python3 chaos.py --adapter adapters/$q/adapter $K --seed $sd --out $D 2>&1 | grep -o 'jobs=.*')" >> $S; done; done
