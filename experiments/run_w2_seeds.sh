#!/bin/sh
# Extra seeds: kill cells of libraries that document a crash guarantee, seeds 4-10 (seeds 1-3 are in results-d10).
# Same settings as run_d10.sh. Output results-w2-seeds/<queue>/kill-s<N>/, summary.txt.
cd "$(dirname "$0")/.."
OUT=results-w2-seeds; mkdir -p $OUT; S=$OUT/summary.txt
for spec in "bullmq|--adapter adapters/bullmq/adapter|" \
            "asynq|--adapter adapters/hibiken-asynq/adapter|" \
            "river|--adapter adapters/river/adapter --backend postgres|" \
            "oban|--adapter adapters/oban/adapter --backend postgres|" \
            "pg-boss|--adapter adapters/pg-boss/adapter --backend postgres|" \
            "rq|--adapter adapters/rq/adapter|--workers 6 --concurrency 1 --supervise" \
            "dramatiq|--adapter adapters/dramatiq/adapter|" \
            "faktory|--adapter adapters/faktory/adapter --backend faktory|"; do
  q=${spec%%|*}; rest=${spec#*|}; A=${rest%%|*}; X=${rest#*|}
  W="--workers 3 --concurrency 4"; [ -n "$X" ] && W="$X"
  C="$A --rate 20 --faults 3 $W --stuck-ms 10000 --pause-s 15 --fault-window 30 --drain 150"
  SS="4 5 6 7 8 9 10"; [ $q = bullmq ] && SS="1 2 3 4 5 6 7 8 9 10"  # BullMQ is not in D10
  for s in $SS; do D=$OUT/$q/kill-s$s; mkdir -p $D
    echo "$q kill-s$s $(python3 chaos.py $C --fault kill --seed $s --out $D 2>&1 | grep -o 'jobs=.*')" >> $S; done
done
echo DONE >> $S
