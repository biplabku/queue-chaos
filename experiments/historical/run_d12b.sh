#!/bin/sh
# D12b: replay the 24 frozen rows of D12b-candidates.md (buggy vs fixed version, row's trigger, 3 seeds + 1 no-fault run per version).
# Parallel instance (ports +300, own docker names) so it can run beside other experiments. NOT yet run when this was written.
# Builds and adapter changes: see D12b-build.md. All 24 rows were buildable (row 17 shares row 16's runs).
export QC_INSTANCE=3
cd "$(dirname "$0")/../.."
W=experiments/historical/work; OUT=results-d12b; mkdir -p $OUT; S=$OUT/summary.txt
R="--rate 20 --faults 3 --workers 3 --concurrency 4 --stuck-ms 10000 --pause-s 15 --fault-window 30 --drain 90"
TERM="--grace-s 2 --long-every 4 --long-ms 8000"
LOAD="--jobs 1200 --rate 40"
# run TAG ADAPTER BACKEND "ENV=.. ENV=.." KEYCHECK(0|1) <chaos.py args...>
run() { tag=$1; ad=$2; be=$3; ev=$4; kc=$5; shift 5; D=$OUT/$tag; mkdir -p $D
  r=$(env $ev python3 chaos.py --adapter $ad --backend $be "$@" --out $D 2>&1 | grep -o 'jobs=.*')
  [ "$kc" = 1 ] && r="$r keycheck: $(python3 tools/keycheck.py 4 $D 2>&1 | tr '\n' ' ')"
  echo "$tag $r" >> $S; }
# row N BACKEND BUGGY_DIR FIXED_DIR TRIGGER "EXTRA FLAGS" "ENV" KEYCHECK
row() { n=$1; be=$2; bd=$3; fd=$4; trig=$5; ex=$6; ev=$7; kc=$8
  case $trig in load) f="--fault none"; ex="$LOAD $ex";; *) f="--fault $trig";; esac
  case $trig in partition) ex="--partition-s 15 $ex";; term) ex="$TERM $ex";; esac
  for pair in buggy:$bd fixed:$fd; do k=${pair%%:*}; d=${pair#*:}
    run row$n-$k-none $W/$d/adapter $be "$ev" $kc $R --fault none --seed 1 $( [ $trig = term ] && echo $TERM )
    for s in 1 2 3; do run row$n-$k-s$s $W/$d/adapter $be "$ev" $kc $R $f $ex --seed $s; done
  done; }

LK="CHAOS_LIMIT_KEYS=4"
row 1  postgres graphile-worker-0.17.3 graphile-worker-0.18.0 load ""            "CHAOS_LIMIT_KEYS=4 CHAOS_LOCALQUEUE=50" 1
row 2  mongo    agenda-6.2.5           agenda-6.2.6           term ""            "" 0
row 3  mongo    agenda-6.2.5           agenda-6.2.6           kill ""            "" 0
row 4  mongo    agenda-6.2.7           agenda-6.2.8           term ""            "" 0
row 5  postgres solid_queue-1.7.0      solid_queue-1.7.1      broker-restart ""  "" 0
row 6  postgres solid_queue-1.6.0      solid_queue-1.7.0      term ""            "" 0
row 7  postgres solid_queue-1.4.0      solid_queue-1.5.0      kill ""            "$LK" 1
row 8  postgres solid_queue-1.1.4      solid_queue-1.1.5      kill ""            "$LK" 1
row 9  postgres solid_queue-1.7.1      solid_queue-1.7.2      pause ""           "$LK" 1
row 10 postgres solid_queue-1.7.0      solid_queue-1.7.1      term ""            "" 0
row 11 postgres solid_queue-1.3.1      solid_queue-1.3.2      load ""            "$LK" 1
row 12 postgres good_job-4.20.0        good_job-4.21.0        load "--supervise" "$LK" 1
row 13 redis    resque-3.0.0           resque-3.1.0           broker-restart ""  "" 0
row 14 postgres pg-boss-12.36.0        pg-boss-12.37.0        term ""            "" 0
row 15 redis    rq-2.12.0              rq-3.0.0               term ""            "CHAOS_RQ_SCHEDULER=1" 0
row 16 redis    celery-5.6.2           celery-5.6.2-kombu-5.7.0 partition ""      "CHAOS_MODE=reliable" 0
# row 17: same versions/trigger/settings as row 16 (kombu 5.6.2 -> 5.7.0, partition); covered by the row16 runs, not repeated.
row 18 redis    celery-5.6.3           celery-5.7.0           broker-restart ""  "CHAOS_MODE=reliable" 0
row 19 redis    celery-5.6.2           celery-5.6.3           broker-restart ""  "CHAOS_MODE=reliable" 0
row 20 redis    arq-0.25.0             arq-0.26.0             term ""            "" 0
row 21 redis    apalis-0.6.3           apalis-0.6.4           broker-restart ""  "" 0
row 22 postgres oban-2.24.0            oban-2.24.1            pause ""           "" 0
row 23 postgres oban-2.24.0            oban-2.24.1            broker-restart ""  "" 0
row 24 redis    sidekiq-8.1.2          sidekiq-8.1.3          term ""            "CHAOS_CAPSULES=2" 0
echo DONE >> $S
