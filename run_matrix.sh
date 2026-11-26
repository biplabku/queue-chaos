#!/bin/sh
# Full study matrix with identical settings for every queue (checker v0.3: steady arrivals,
# exactly 3 faults per run, so every queue gets the same fault exposure while busy).
# Usage: ./run_matrix.sh [seeds] [out_dir]      Progress: <out_dir>/progress.log
SEEDS=${1:-10}
OUT=${2:-results}
COMMON="--rate 20 --faults 3 --workers 3 --concurrency 4 --stuck-ms 10000 --pause-s 15 --fault-window 30 --drain 60 --out $OUT"
mkdir -p "$OUT"
LOG="$OUT/progress.log"
run() {  # $1=label, $2=mode, rest = chaos.py args
  label=$1; mode=$2; shift 2
  line=$(CHAOS_MODE=$mode python3 chaos.py "$@" $COMMON 2>&1 | grep "jobs=")
  echo "$(date +%H:%M:%S) $label mode=$mode $line" >> "$LOG"
}
cell() {  # $1=label $2=mode $3=adapter $4=backend [extra]
  label=$1; mode=$2; ad=$3; be=$4; shift 4
  for s in 1 2 3; do run "$label" "$mode" --adapter "$ad" --backend "$be" --fault none --seed "$s" "$@"; done
  for f in kill pause broker-restart; do
    s=1; while [ $s -le "$SEEDS" ]; do
      run "$label" "$mode" --adapter "$ad" --backend "$be" --fault "$f" --seed "$s" "$@"; s=$((s + 1))
    done
  done
}
AQ=adapters/asyncq/target/release/chaos-adapter-asyncq
AP=adapters/apalis/target/release/chaos-adapter-apalis
CE=adapters/celery/adapter
BQ=adapters/bullmq/adapter
CTL=adapters/asyncq-0.1.9/target/release/chaos-adapter-asyncq-019
for be in redis postgres; do cell asyncq "" $AQ $be; done
for be in redis postgres; do cell apalis "" $AP $be; done
for be in redis postgres; do
  s=1; while [ $s -le "$SEEDS" ]; do run apalis-supervised "" --adapter $AP --backend $be --fault broker-restart --seed $s --supervise; s=$((s + 1)); done
done
for m in default reliable; do cell celery $m $CE redis; done
cell bullmq "" $BQ redis
cell asyncq-0.1.9-control "" $CTL redis   # known-buggy control: must be flagged
echo "$(date +%H:%M:%S) DONE" >> "$LOG"
