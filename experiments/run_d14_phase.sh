#!/bin/sh
# D14: phase-triggered faults. Each fault fires on the worker that just printed START or END:
#   kill-end    SIGKILL right after a job's END (handler done, ack/finalize not yet written)
#   pause-end   SIGSTOP right after END for 15 s (> 10 s lease): the late ack races the re-run
#   term-start  SIGTERM right after a START, long jobs, 1 s grace (deploy while a job just began)
# Output results-d14/<queue>/<cell>-s<seed>/, summary.txt. One run at a time on QC_INSTANCE (default 3).
cd "$(dirname "$0")/.."
export QC_INSTANCE=${QC_INSTANCE:-3}
OUT=results-d14; mkdir -p $OUT; S=$OUT/summary.txt
run() { q=$1; env=$2; tag=$3; shift 3; D=$OUT/$q/$tag; mkdir -p $D
  echo "$q $tag $(env $env python3 chaos.py "$@" --out $D 2>&1 | grep -o 'jobs=.*')" >> $S; }
for spec in "sidekiq|X=1|--adapter adapters/sidekiq/adapter|" \
            "asynq|X=1|--adapter adapters/hibiken-asynq/adapter|" \
            "river|X=1|--adapter adapters/river/adapter --backend postgres|" \
            "oban|X=1|--adapter adapters/oban/adapter --backend postgres|" \
            "pg-boss|X=1|--adapter adapters/pg-boss/adapter --backend postgres|" \
            "rq|X=1|--adapter adapters/rq/adapter|--workers 6 --concurrency 1 --supervise" \
            "good_job|RAILS_ENV=production|--adapter adapters/good_job/adapter --backend postgres|--supervise" \
            "solid_queue|X=1|--adapter adapters/solid_queue/adapter --backend postgres|" \
            "dramatiq|X=1|--adapter adapters/dramatiq/adapter|" \
            "huey|X=1|--adapter adapters/huey/adapter|" \
            "resque|X=1|--adapter adapters/resque/adapter|" \
            "graphile-worker|X=1|--adapter adapters/graphile-worker/adapter --backend postgres|" \
            "arq|X=1|--adapter adapters/arq/adapter|" \
            "faktory|X=1|--adapter adapters/faktory/adapter --backend faktory|" \
            "bullmq|X=1|--adapter adapters/bullmq/adapter|" \
            "celery-reliable|CHAOS_MODE=reliable|--adapter adapters/celery/adapter|" \
            "apalis-redis|X=1|--adapter adapters/apalis/target/release/chaos-adapter-apalis|--workers 3 --concurrency 4 --supervise" \
            "apalis-pg|X=1|--adapter adapters/apalis/target/release/chaos-adapter-apalis --backend postgres|--workers 3 --concurrency 4 --supervise" \
            "agenda|X=1|--adapter adapters/agenda/adapter --backend mongo|"; do
  q=${spec%%|*}; rest=${spec#*|}; E=${rest%%|*}; rest=${rest#*|}; A=${rest%%|*}; X=${rest#*|}
  W="--workers 3 --concurrency 4"; [ -n "$X" ] && W="$X"
  C="$A --rate 20 --faults 3 $W --stuck-ms 10000 --fault-window 30 --drain 150"
  for s in 1 2 3; do run $q "$E" kill-end-s$s  $C --fault kill  --phase end --seed $s; done
  for s in 1 2 3; do run $q "$E" pause-end-s$s $C --fault pause --phase end --pause-s 15 --seed $s; done
  L="$A --faults 3 $W --stuck-ms 10000 --fault-window 30 --drain 150 --jobs 400 --long-every 4 --long-ms 8000"
  for s in 1 2 3; do run $q "$E" term-start-s$s $L --fault term --phase start --grace-s 1 --seed $s; done
done
echo DONE >> $S
