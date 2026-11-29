#!/bin/sh
# Bug-hunt campaign: every queue x seeded MIXED faults (kill/term/pause/broker-restart/partition drawn per
# injection, overlapping), 10 faults in 60 s, 30 jobs/s, a long job per batch, short lease, supervised workers.
# grace 3 s (not <= 2: the Sidekiq -t<=2 loss is already reported). asyncq (author's crate) excluded.
# Usage: experiments/run_harsh.sh [first_seed] [last_seed]   Output: results-harsh/<queue>/s<seed>/, summary.txt
cd "$(dirname "$0")/.."
S1=${1:-1}; S2=${2:-5}; OUT=results-harsh; mkdir -p $OUT; S=$OUT/summary.txt
H="--fault mix --faults 10 --fault-window 60 --rate 30 --stuck-ms 6000 --pause-s 3 --partition-s 4 --grace-s 3 --long-every 30 --long-ms 4000 --drain 180 --supervise"
run() { q=$1; envs=$2; shift 2; s=$S1; while [ $s -le $S2 ]; do D=$OUT/$q/s$s; mkdir -p $D
  line=$(env $envs python3 chaos.py "$@" $H --seed $s --out $D 2>&1 | grep -o 'jobs=.*')
  echo "$q s$s $line cancels=$(cat $D/*.events.tsv 2>/dev/null | grep -c '^CANCEL') ferr=$(cat $D/*.events.tsv 2>/dev/null | grep -c '^FAULT_ERROR')" >> $S
  s=$((s + 1)); done; }
if [ "${QC_INSTANCE:-0}" = 0 ]; then  # one-off follow-ups: instance 0 only
# D12 Celery #3802 rerun (first attempt invalid: py3.12 venvs lacked `packaging`, workers never started)
W12=experiments/historical/work; R12="--rate 20 --faults 3 --workers 3 --concurrency 4 --stuck-ms 10000 --pause-s 15 --fault-window 30 --drain 90"
for v in 5.4.0 main; do for sd in 1 2 3; do D=results-historical/celery-$v-term-g10-s$sd; mkdir -p $D
  echo "celery-$v-term-g10-s$sd $(CHAOS_MODE=reliable python3 chaos.py --adapter $W12/celery-$v/adapter $R12 --fault term --grace-s 10 --seed $sd --out $D 2>&1 | grep -o 'jobs=.*')" >> results-historical/summary.txt; done; done
# D11 follow-up (before the hunt): M12 kill was not exercised in seed 1 (0 redelivered); M01 equivalence check
MC="--rate 20 --faults 3 --workers 3 --concurrency 4 --stuck-ms 10000 --pause-s 15 --fault-window 30 --drain 60"
ML="--jobs 200 --long-every 4 --long-ms 15000 --workers 3 --concurrency 4 --stuck-ms 10000 --fault none --drain 90"
for sd in 2 3 4; do D=results-mutants/M12-stall-limit-off-by-one/kill-s$sd; mkdir -p $D
  echo "M12-stall-limit-off-by-one kill s$sd $(python3 chaos.py --adapter experiments/mutants/work/M12-stall-limit-off-by-one/adapter $MC --fault kill --seed $sd --out $D 2>&1 | grep -o 'jobs=.*')" >> results-mutants/summary-followup.txt
  D=results-mutants/REF/kill-s$sd; mkdir -p $D
  echo "REF kill s$sd $(python3 chaos.py --adapter adapters/bullmq/adapter $MC --fault kill --seed $sd --out $D 2>&1 | grep -o 'jobs=.*')" >> results-mutants/summary-followup.txt; done
for sd in 2 3; do D=results-mutants/M01-stall-ignores-lock/long-s$sd; mkdir -p $D
  echo "M01-stall-ignores-lock long s$sd $(python3 chaos.py --adapter experiments/mutants/work/M01-stall-ignores-lock/adapter $ML --seed $sd --out $D 2>&1 | grep -o 'jobs=.*')" >> results-mutants/summary-followup.txt; done
fi
W="--workers 4 --concurrency 4"
run bullmq          "X=1"                 --adapter adapters/bullmq/adapter $W
run celery-reliable "CHAOS_MODE=reliable" --adapter adapters/celery/adapter $W
run apalis-redis    "X=1"                 --adapter adapters/apalis/target/release/chaos-adapter-apalis $W
run apalis-pg       "X=1"                 --adapter adapters/apalis/target/release/chaos-adapter-apalis --backend postgres $W
run sidekiq         "X=1"                 --adapter adapters/sidekiq/adapter $W
run asynq           "X=1"                 --adapter adapters/hibiken-asynq/adapter $W
run river           "X=1"                 --adapter adapters/river/adapter --backend postgres $W
run oban            "X=1"                 --adapter adapters/oban/adapter --backend postgres $W
run pg-boss         "X=1"                 --adapter adapters/pg-boss/adapter --backend postgres $W
run rq              "X=1"                 --adapter adapters/rq/adapter --workers 8 --concurrency 1
run good_job        "X=1"                 --adapter adapters/good_job/adapter --backend postgres $W
run solid_queue     "X=1"                 --adapter adapters/solid_queue/adapter --backend postgres $W
run dramatiq        "X=1"                 --adapter adapters/dramatiq/adapter $W
run huey            "X=1"                 --adapter adapters/huey/adapter $W
run resque          "X=1"                 --adapter adapters/resque/adapter $W
run graphile-worker "X=1"                 --adapter adapters/graphile-worker/adapter --backend postgres $W
run arq             "X=1"                 --adapter adapters/arq/adapter $W
run faktory         "X=1"                 --adapter adapters/faktory/adapter --backend faktory $W
echo "DONE s$S1-$S2" >> $S
