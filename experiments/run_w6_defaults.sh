#!/bin/sh
# Defaults check: BullMQ at its production defaults (lockDuration = stalledInterval = 30 s) instead of 10 s.
# Pause stays 15 s (< 30 s lock, so no stall expected); drain 150 s covers the 30 s detection.
cd "$(dirname "$0")/.."
OUT=results-w6-defaults; mkdir -p $OUT; S=$OUT/summary.txt
C="--adapter adapters/bullmq/adapter --rate 20 --faults 3 --workers 3 --concurrency 4 --stuck-ms 30000 --pause-s 15 --fault-window 30 --drain 150"
for f in kill pause broker-restart partition; do for s in 1 2 3; do D=$OUT/bullmq/$f-s$s; mkdir -p $D
  echo "bullmq-default30s $f-s$s $(python3 chaos.py $C --fault $f --seed $s --out $D 2>&1 | grep -o 'jobs=.*')" >> $S; done; done
echo DONE >> $S
