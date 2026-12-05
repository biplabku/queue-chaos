#!/bin/sh
# D12 extension: more seeds for the race-type historical bugs, same settings as run_historical.sh.
# Seeds continue from the original runs so no run is repeated. Output results-historical-ext/, summary.txt.
cd "$(dirname "$0")/../.."
W=experiments/historical/work; OUT=results-historical-ext; mkdir -p $OUT; S=$OUT/summary.txt
R="--rate 20 --faults 3 --workers 3 --concurrency 4 --stuck-ms 10000 --pause-s 15 --fault-window 30 --drain 90"
run() { tag=$1; ad=$2; shift 2; D=$OUT/$tag; mkdir -p $D
  echo "$tag $(python3 chaos.py --adapter $ad "$@" --out $D 2>&1 | grep -o 'jobs=.*')" >> $S; }
for v in 6.3.2 6.3.3 6.0.6 6.0.7; do   # BullMQ #4586 (6.3.x) and #4479 (6.0.x)
  for s in 3 4 5 6 7 8 9 10; do run bullmq-$v-partition15-s$s $W/bullmq-$v/adapter $R --fault partition --partition-s 15 --seed $s; done
done
for v in 6.3.2 6.3.3; do for s in 2 3 4 5 6; do run bullmq-$v-broker-restart-s$s $W/bullmq-$v/adapter $R --fault broker-restart --seed $s; done; done
for v in 0.47.0 0.48.0; do   # River JobRescuer
  for s in 4 5 6 7 8 9 10; do run river-$v-pause-s$s $W/river-$v/adapter --backend postgres $R --fault pause --seed $s; done
done
echo DONE >> $S
