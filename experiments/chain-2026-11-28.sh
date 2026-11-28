#!/bin/sh
# Afternoon chain (one harness run at a time): RQ supervised reruns -> GoodJob suite -> BullMQ mutant detection.
cd "$(dirname "$0")/.."
S=results-rq-smoke/summary.txt
C="--adapter adapters/rq/adapter --rate 20 --faults 3 --workers 6 --concurrency 1 --stuck-ms 10000 --fault-window 30 --drain 150 --seed 1 --supervise"
for f in broker-restart partition; do D=results-rq-smoke/$f-supervised; mkdir -p $D
  echo "$f-supervised $(python3 chaos.py $C --out $D --fault $f 2>&1 | grep -o 'jobs=.*')" >> $S; done
G=results-goodjob-smoke; mkdir -p $G; S=$G/summary.txt
echo "none $(python3 chaos.py --adapter adapters/good_job/adapter --backend postgres --fault none --jobs 300 --out $G/none 2>&1 | grep -o 'jobs=.*')" >> $S
C="--adapter adapters/good_job/adapter --backend postgres --rate 20 --faults 3 --workers 3 --concurrency 4 --stuck-ms 10000 --pause-s 15 --fault-window 30 --drain 150 --seed 1"
for f in kill pause broker-restart partition; do D=$G/$f; mkdir -p $D
  echo "$f $(python3 chaos.py $C --out $D --fault $f 2>&1 | grep -o 'jobs=.*')" >> $S; done
for g in 1 5; do D=$G/term-long-g$g; mkdir -p $D
  echo "term-long-g$g $(python3 chaos.py --adapter adapters/good_job/adapter --backend postgres --faults 3 --workers 3 --concurrency 4 --fault-window 30 --drain 150 --jobs 400 --long-every 4 --long-ms 8000 --seed 1 --out $D --fault term --grace-s $g 2>&1 | grep -o 'jobs=.*') cancels=$(grep -c '^CANCEL' $D/*.events.tsv) exits=$(grep -hE '^(TERM|EXIT|KILL)' $D/*.events.tsv | awk '{printf "%s:%s,", $1, substr($4,9)}')" >> $S; done
echo DONE >> $S
experiments/mutants/run_detection.sh 1
