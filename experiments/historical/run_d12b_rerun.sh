#!/bin/sh
# D12b rerun (2026-12-05): rows that failed for harness reasons; see D12b-results.md "Fixes needed".
# Parallel instance (ports +300, own docker names) so it can run beside other experiments. NOT yet run when this was written.
# Builds and adapter changes: see D12b-build.md. All 24 rows were buildable (row 17 shares row 16's runs).
export QC_INSTANCE=3
cd "$(dirname "$0")/../.."
W=experiments/historical/work; OUT=results-d12b-rerun; mkdir -p $OUT; S=$OUT/summary.txt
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
  for pair in ${SIDES:-buggy:$bd fixed:$fd}; do k=${pair%%:*}; d=${pair#*:}
    run row$n-$k-none $W/$d/adapter $be "$ev" $kc $R --fault none --seed 1 $( [ $trig = term ] && echo $TERM )
    for s in 1 2 3; do run row$n-$k-s$s $W/$d/adapter $be "$ev" $kc $R $f $ex --seed $s; done
  done; }

LK="CHAOS_LIMIT_KEYS=4"
row 8  postgres solid_queue-1.1.4      solid_queue-1.1.5      kill ""            "$LK" 1
row 20 redis    arq-0.25.0             arq-0.26.0             term ""            "" 0
SIDES="fixed:celery-5.6.2-kombu-5.7.0" row 16 redis celery-5.6.2 celery-5.6.2-kombu-5.7.0 partition "" "CHAOS_MODE=reliable" 0
SIDES="fixed:celery-5.7.0"             row 18 redis celery-5.6.3 celery-5.7.0 broker-restart "" "CHAOS_MODE=reliable" 0
SIDES="fixed:apalis-0.6.4"             row 21 redis apalis-0.6.3 apalis-0.6.4 broker-restart "" "" 0
echo DONE >> $S
