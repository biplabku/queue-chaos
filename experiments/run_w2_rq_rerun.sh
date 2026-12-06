#!/bin/sh
# 2026-12-06: rq kill s8-s10 in results-w2-seeds overlapped host sleeps (tools/sleepcheck.py): s8 1 fault/100 jobs,
# s9 0 faults/20 jobs, s10 1 fault/160 jobs. Old dirs moved to results-w2-seeds/_slept/; rerun with identical settings
# (run_w2_seeds.sh) under caffeinate. Paper line ~324 (80 runs, 46,480 jobs) to be corrected in the revision.
cd "$(dirname "$0")/.."
OUT=results-w2-seeds; S=$OUT/summary-rq-rerun.txt; mkdir -p $OUT/_slept
C="--adapter adapters/rq/adapter --rate 20 --faults 3 --workers 6 --concurrency 1 --supervise --stuck-ms 10000 --pause-s 15 --fault-window 30 --drain 150"
for s in 8 9 10; do D=$OUT/rq/kill-s$s
  [ -d $D ] && mv $D $OUT/_slept/rq-kill-s$s; mkdir -p $D
  echo "rq kill-s$s $(python3 chaos.py $C --fault kill --seed $s --out $D 2>&1 | grep -o 'jobs=.*')" >> $S; done
python3 tools/sleepcheck.py $OUT/rq >> $S
echo DONE >> $S
