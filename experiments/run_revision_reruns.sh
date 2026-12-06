#!/bin/sh
# Paper revision reruns (2026-12-06).
# 1) rq kill seeds 1-10, W2/D10 settings but --drain 450: an idle rq 3.0.1 worker recovers a job stuck in the
#    intermediate queue only after ~406 s (rq#1644), so the claim should rest on the harness result, not on our argument.
# 2) river 0.48.0 pause s5 (overlapped a host sleep), original historical-ext settings.
# Run under caffeinate -is. Output results-revision/, summary.txt, then sleepcheck.
cd "$(dirname "$0")/.."
OUT=results-revision; mkdir -p $OUT; S=$OUT/summary.txt
C="--adapter adapters/rq/adapter --rate 20 --faults 3 --workers 6 --concurrency 1 --supervise --stuck-ms 10000 --pause-s 15 --fault-window 30 --drain 450"
for s in 1 2 3 4 5 6 7 8 9 10; do D=$OUT/rq-kill-drain450-s$s; mkdir -p $D
  echo "rq-kill-drain450-s$s $(python3 chaos.py $C --fault kill --seed $s --out $D 2>&1 | grep -o 'jobs=.*')" >> $S; done
R="--rate 20 --faults 3 --workers 3 --concurrency 4 --stuck-ms 10000 --pause-s 15 --fault-window 30 --drain 90"
D=$OUT/river-0.48.0-pause-s5-rerun; mkdir -p $D
echo "river-0.48.0-pause-s5-rerun $(python3 chaos.py --adapter experiments/historical/work/river-0.48.0/adapter --backend postgres $R --fault pause --seed 5 --out $D 2>&1 | grep -o 'jobs=.*')" >> $S
python3 tools/sleepcheck.py $OUT >> $S
echo DONE >> $S
