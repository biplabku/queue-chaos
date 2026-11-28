#!/bin/sh
# Partition matrix (checker v0.5): every queue, partitions shorter (5 s) and longer (15 s) than the 10 s lease.
# Usage: ./run_partition.sh [seeds] [out_dir]      Progress: <out_dir>/progress.log
SEEDS=${1:-10}
OUT=${2:-results-partition}
COMMON="--rate 20 --faults 2 --workers 3 --concurrency 4 --stuck-ms 10000 --fault-window 30 --drain 60 --fault partition --out $OUT"
mkdir -p "$OUT"; LOG="$OUT/progress.log"
run() { lbl=$1; mode=$2; shift 2
  line=$(CHAOS_MODE=$mode python3 chaos.py "$@" $COMMON 2>&1 | grep "jobs=")
  echo "$(date +%H:%M:%S) $lbl mode=$mode $line" >> "$LOG"; }
cell() { label=$1; mode=$2; ad=$3; be=$4; shift 4
  for ps in 5 15; do s=1; while [ $s -le "$SEEDS" ]; do
    run "$label-p$ps" "$mode" --adapter "$ad" --backend "$be" --partition-s $ps --seed $s "$@"; s=$((s + 1)); done; done; }
AQ=adapters/asyncq/target/release/chaos-adapter-asyncq
AP=adapters/apalis/target/release/chaos-adapter-apalis
CE=adapters/celery/adapter
BQ=adapters/bullmq/adapter
CTL=adapters/asyncq-0.1.9/target/release/chaos-adapter-asyncq-019
for be in redis postgres; do cell asyncq "" $AQ $be; done
for be in redis postgres; do cell apalis "" $AP $be --supervise; done
for m in default reliable; do cell celery $m $CE redis; done
cell bullmq "" $BQ redis
cell asyncq-0.1.9-control "" $CTL redis
echo "$(date +%H:%M:%S) DONE" >> "$LOG"
