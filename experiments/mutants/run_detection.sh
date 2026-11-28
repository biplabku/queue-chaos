#!/bin/sh
# Detection runs for the BullMQ seeded-bug suite. Usage: experiments/mutants/run_detection.sh [seed]
# Reference (unmodified) BullMQ first, then each mutant, same configs. One run at a time (shared ports).
cd "$(dirname "$0")/../.."
SEED=${1:-1}; OUT=results-mutants; mkdir -p $OUT
C="--rate 20 --faults 3 --workers 3 --concurrency 4 --stuck-ms 10000 --pause-s 15 --fault-window 30 --drain 60 --seed $SEED"
L="--jobs 200 --long-every 4 --long-ms 15000 --workers 3 --concurrency 4 --stuck-ms 10000 --fault none --drain 90 --seed $SEED"
for m in REF $(ls experiments/mutants/work); do
  ad=experiments/mutants/work/$m/adapter; [ $m = REF ] && ad=adapters/bullmq/adapter
  for f in none kill pause broker-restart partition; do
    D=$OUT/$m/$f-s$SEED; mkdir -p $D
    echo "$m $f s$SEED $(python3 chaos.py --adapter $ad $C --fault $f --out $D 2>&1 | grep -o 'jobs=.*')" >> $OUT/summary.txt
  done
  D=$OUT/$m/long-s$SEED; mkdir -p $D
  echo "$m long s$SEED $(python3 chaos.py --adapter $ad $L --out $D 2>&1 | grep -o 'jobs=.*')" >> $OUT/summary.txt
done
echo "DONE s$SEED" >> $OUT/summary.txt
