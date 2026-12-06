#!/bin/sh
# D12b flag 2 (2026-12-06): agenda rows 2 and 4 duplicate jobs even without faults on both versions. Hypothesis: agenda
# #1824 (stale lock after waiting in the local queue). Rerun both rows with PR #1825 backported to every version
# (patch_pr1825.py -> work/agenda-<v>-pr1825). Same run_d12b.sh settings; own instance; run under caffeinate -is.
export QC_INSTANCE=6
cd "$(dirname "$0")/../.."
W=experiments/historical/work; OUT=results-d12b-agenda-pr1825; mkdir -p $OUT; S=$OUT/summary.txt
R="--rate 20 --faults 3 --workers 3 --concurrency 4 --stuck-ms 10000 --pause-s 15 --fault-window 30 --drain 90"
TERM="--grace-s 2 --long-every 4 --long-ms 8000"
run() { tag=$1; ad=$2; shift 2; D=$OUT/$tag; mkdir -p $D
  echo "$tag $(python3 chaos.py --adapter $ad --backend mongo "$@" --out $D 2>&1 | grep -o 'jobs=.*')" >> $S; }
for spec in "2 buggy 6.2.5" "2 fixed 6.2.6" "4 buggy 6.2.7" "4 fixed 6.2.8"; do set -- $spec; n=$1; k=$2; v=$3
  A=$W/agenda-$v-pr1825/adapter
  run row$n-$k-none $A $R --fault none --seed 1 $TERM
  for s in 1 2 3; do run row$n-$k-s$s $A $R --fault term $TERM --seed $s; done
done
python3 tools/sleepcheck.py $OUT >> $S
echo DONE >> $S
