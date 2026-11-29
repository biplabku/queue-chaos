#!/bin/sh
# D10: full fault matrix for the new queues (one run at a time). Output results-d10/<queue>/<run>/, summary.txt.
cd "$(dirname "$0")/.."
OUT=results-d10; mkdir -p $OUT; S=$OUT/summary.txt
run() { q=$1; tag=$2; shift 2; grep -q "^$q $tag " $S && return; D=$OUT/$q/$tag; mkdir -p $D
  echo "$q $tag $(python3 chaos.py "$@" --out $D 2>&1 | grep -o 'jobs=.*') cancels=$(cat $D/*.events.tsv 2>/dev/null | grep -c '^CANCEL')" >> $S; }
for spec in "sidekiq|--adapter adapters/sidekiq/adapter|" \
            "asynq|--adapter adapters/hibiken-asynq/adapter|" \
            "river|--adapter adapters/river/adapter --backend postgres|" \
            "oban|--adapter adapters/oban/adapter --backend postgres|" \
            "pg-boss|--adapter adapters/pg-boss/adapter --backend postgres|" \
            "rq|--adapter adapters/rq/adapter|--workers 6 --concurrency 1 --supervise" \
            "good_job|--adapter adapters/good_job/adapter --backend postgres|--supervise" \
            "solid_queue|--adapter adapters/solid_queue/adapter --backend postgres|" \
            "dramatiq|--adapter adapters/dramatiq/adapter|" \
            "huey|--adapter adapters/huey/adapter|" \
            "resque|--adapter adapters/resque/adapter|" \
            "graphile-worker|--adapter adapters/graphile-worker/adapter --backend postgres|" \
            "arq|--adapter adapters/arq/adapter|" \
            "faktory|--adapter adapters/faktory/adapter --backend faktory|"; do
  q=${spec%%|*}; rest=${spec#*|}; A=${rest%%|*}; X=${rest#*|}
  W="--workers 3 --concurrency 4"; [ -n "$X" ] && W="$X"
  C="$A --rate 20 --faults 3 $W --stuck-ms 10000 --pause-s 15 --fault-window 30 --drain 150"
  for s in 1 2; do run $q none-s$s $C --fault none --seed $s; done
  for f in kill pause broker-restart partition; do for s in 1 2 3; do run $q $f-s$s $C --fault $f --seed $s; done; done
  L="$A --faults 3 $W --stuck-ms 10000 --fault-window 30 --drain 150 --jobs 400 --long-every 4 --long-ms 8000"
  for g in 5 1; do for s in 1 2; do run $q term-long-g$g-s$s $L --fault term --grace-s $g --seed $s; done; done
done
echo DONE >> $S
