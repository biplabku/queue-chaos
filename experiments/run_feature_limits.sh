#!/bin/sh
# Feature mode: per-key concurrency limits (limit 1 per key, 4 keys) under faults. Solid Queue limits_concurrency,
# GoodJob perform_limit. Property: no two executions of same-key jobs overlap (tools/keycheck.py).
# A no-fault run per library first validates the setup (must show overlaps=0).
cd "$(dirname "$0")/.."
OUT=results-feature-limits; mkdir -p $OUT; S=$OUT/summary.txt
export CHAOS_LIMIT_KEYS=4
for spec in "solid_queue|--adapter adapters/solid_queue/adapter --backend postgres" \
            "good_job|--adapter adapters/good_job/adapter --backend postgres --supervise"; do
  q=${spec%%|*}; A=${spec#*|}
  C="$A --rate 20 --faults 3 --workers 3 --concurrency 4 --stuck-ms 10000 --pause-s 15 --fault-window 30 --drain 150"
  for f in none kill term pause broker-restart partition; do
    SS="1 2 3"; [ $f = none ] && SS="1"
    for s in $SS; do D=$OUT/$q/$f-s$s; mkdir -p $D
      r=$(python3 chaos.py $C --fault $f --seed $s --out $D 2>&1 | grep -o 'jobs=.*')
      echo "$q $f-s$s $r | $(python3 tools/keycheck.py 4 $D | sed 's/.*: //')" >> $S
    done
  done
done
echo DONE >> $S
