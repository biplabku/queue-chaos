#!/bin/sh
# A/B two adapters (e.g. stock vs patched, or two configs) on the same seeds, alternating runs.
# usage: examples/ab-compare.sh <adapter-A> <adapter-B> "<queue-chaos args>" [seeds]
# example: examples/ab-compare.sh adapters/celery/adapter ./celery-patched/adapter "--backend redis --fault partition" 10
set -eu
A=$1; B=$2; ARGS=$3; N=${4:-5}
QC=${QC:-queue-chaos}
OUT=${OUT:-results-ab}
mkdir -p "$OUT"
for s in $(seq 1 "$N"); do
  for side in A B; do
    if [ $side = A ]; then ad=$A; else ad=$B; fi
    # shellcheck disable=SC2086
    line=$($QC --adapter "$ad" $ARGS --seed "$s" --out "$OUT/$side" 2>/dev/null | grep 'jobs=' | tail -1) || true
    echo "$side seed$s: ${line#*: }" | tee -a "$OUT/summary.txt"
  done
done
echo "--- totals over $N seeds"
for side in A B; do
  grep "^$side " "$OUT/summary.txt" | tail -n "$N" | awk -v s=$side '
    { for (i = 1; i <= NF; i++) { split($i, kv, "="); t[kv[1]] += kv[2] } }
    END { printf "%s: lost=%d concurrent=%d dup_unexplained=%d (jobs=%d)\n", s, t["lost"], t["concurrent"], t["dup_unexplained"], t["jobs"] }'
done
