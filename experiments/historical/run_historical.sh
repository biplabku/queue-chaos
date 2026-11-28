#!/bin/sh
# D12: run buggy vs fixed versions of documented, fixed delivery bugs under the fault that should expose them.
# Every candidate with a harness-visible symptom is run; every outcome is reported (see experiments/historical/BUGS.md).
cd "$(dirname "$0")/../.."
W=experiments/historical/work; OUT=results-historical; mkdir -p $OUT; S=$OUT/summary.txt
R="--rate 20 --faults 3 --workers 3 --concurrency 4 --stuck-ms 10000 --pause-s 15 --fault-window 30 --drain 90"
run() { tag=$1; ad=$2; shift 2; D=$OUT/$tag; mkdir -p $D
  echo "$tag $(python3 chaos.py --adapter $ad "$@" --out $D 2>&1 | grep -o 'jobs=.*')" >> $S; }
# GoodJob adapter re-validation (first harness smoke failed: CLI resolved config/environment.rb from cwd; fixed)
G=results-goodjob-smoke-v2; mkdir -p $G
for f in none kill; do echo "goodjob-smoke $f $(python3 chaos.py --adapter adapters/good_job/adapter --backend postgres $R --fault $f --supervise --seed 1 --out $G/$f 2>&1 | grep -o 'jobs=.*')" >> $S; done
for v in 6.3.2 6.3.3 6.0.6 6.0.7; do
  run bullmq-$v-none $W/bullmq-$v/adapter $R --fault none --seed 1
  for s in 1 2; do run bullmq-$v-partition15-s$s $W/bullmq-$v/adapter $R --fault partition --partition-s 15 --seed $s; done
  run bullmq-$v-broker-restart-s1 $W/bullmq-$v/adapter $R --fault broker-restart --seed 1
done
for v in 0.47.0 0.48.0; do
  run river-$v-none $W/river-$v/adapter --backend postgres $R --fault none --seed 1
  for s in 1 2 3; do run river-$v-pause-s$s $W/river-$v/adapter --backend postgres $R --fault pause --seed $s; done
done
for v in 4.23.0 4.23.1; do
  run goodjob-$v-none $W/good_job-$v/adapter --backend postgres $R --fault none --seed 1
  for s in 1 2; do run goodjob-$v-broker-restart-s$s $W/good_job-$v/adapter --backend postgres $R --fault broker-restart --supervise --seed $s; done
done
# Celery #3802 (task given to a pool child as warm shutdown starts: runs, never acked, runs again): 5.4.0 vs main@97f05d7 (PR #11076)
for v in 5.4.0 main; do for s in 1 2 3; do D=$OUT/celery-$v-term-g10-s$s; mkdir -p $D
  echo "celery-$v-term-g10-s$s $(CHAOS_MODE=reliable python3 chaos.py --adapter $W/celery-$v/adapter $R --fault term --grace-s 10 --seed $s --out $D 2>&1 | grep -o 'jobs=.*')" >> $S; done; done
# RQ multi-queue dequeue (rq#1716/#2079): 1 queue (LMOVE + intermediate queue) vs 2 queues (BLPOP), same faults
Q="--adapter adapters/rq/adapter --rate 20 --faults 3 --workers 6 --concurrency 1 --stuck-ms 10000 --fault-window 30 --drain 150 --supervise"
QL="--adapter adapters/rq/adapter --faults 3 --workers 6 --concurrency 1 --fault-window 30 --drain 150 --jobs 400 --long-every 4 --long-ms 8000 --supervise"
for n in 1 2; do
  for f in partition kill; do for s in 1 2 3; do D=$OUT/rq-q$n-$f-s$s; mkdir -p $D
    echo "rq-q$n-$f-s$s $(CHAOS_RQ_QUEUES=$n python3 chaos.py $Q --fault $f --seed $s --out $D 2>&1 | grep -o 'jobs=.*')" >> $S; done; done
  for s in 1 2; do D=$OUT/rq-q$n-term-g1-s$s; mkdir -p $D
    echo "rq-q$n-term-g1-s$s $(CHAOS_RQ_QUEUES=$n python3 chaos.py $QL --fault term --grace-s 1 --seed $s --out $D 2>&1 | grep -o 'jobs=.*')" >> $S; done
done
echo DONE >> $S
