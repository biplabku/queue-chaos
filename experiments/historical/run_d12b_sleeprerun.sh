#!/bin/sh
# 2026-12-06: rerun the 17 D12b runs that overlapped a host sleep (tools/sleepcheck.py; row16-fixed-s1 already
# superseded by results-d12b-rerun). Exact run_d12b.sh arguments, own instance, under caffeinate -is.
export QC_INSTANCE=5
cd "$(dirname "$0")/../.."
W=experiments/historical/work; OUT=results-d12b-sleeprerun; mkdir -p $OUT; S=$OUT/summary.txt
R="--rate 20 --faults 3 --workers 3 --concurrency 4 --stuck-ms 10000 --pause-s 15 --fault-window 30 --drain 90"
TERM="--grace-s 2 --long-every 4 --long-ms 8000"; LOAD="--jobs 1200 --rate 40"; LK="CHAOS_LIMIT_KEYS=4"
run() { tag=$1; ad=$2; be=$3; ev=$4; kc=$5; shift 5; D=$OUT/$tag; mkdir -p $D
  r=$(env $ev python3 chaos.py --adapter $ad --backend $be "$@" --out $D 2>&1 | grep -o 'jobs=.*')
  [ "$kc" = 1 ] && r="$r keycheck: $(python3 tools/keycheck.py 4 $D 2>&1 | tr '\n' ' ')"
  echo "$tag $r" >> $S; }
# one N SIDE(buggy|fixed) RUN(none|1|2|3) BACKEND BUGGY_DIR FIXED_DIR TRIGGER "EXTRA" "ENV" KEYCHECK
one() { n=$1; k=$2; s=$3; be=$4; bd=$5; fd=$6; trig=$7; ex=$8; ev=$9; kc=${10}
  [ $k = buggy ] && d=$bd || d=$fd
  case $trig in load) f="--fault none"; ex="$LOAD $ex";; *) f="--fault $trig";; esac
  case $trig in partition) ex="--partition-s 15 $ex";; term) ex="$TERM $ex";; esac
  if [ $s = none ]; then run row$n-$k-none $W/$d/adapter $be "$ev" $kc $R --fault none --seed 1 $( [ $trig = term ] && echo $TERM )
  else run row$n-$k-s$s $W/$d/adapter $be "$ev" $kc $R $f $ex --seed $s; fi; }
R7="postgres solid_queue-1.4.0 solid_queue-1.5.0 kill"
for x in "buggy 2" "buggy 3" "fixed none" "fixed 1"; do one 7 $x $R7 "" "$LK" 1; done
one 12 fixed 3 postgres good_job-4.20.0 good_job-4.21.0 load "--supervise" "$LK" 1
for x in "buggy none" "buggy 1" "buggy 2" "buggy 3" "fixed none" "fixed 2" "fixed 3"; do one 13 $x redis resque-3.0.0 resque-3.1.0 broker-restart "" "" 0; done
for x in "buggy none" "buggy 1" "buggy 2"; do one 14 $x postgres pg-boss-12.36.0 pg-boss-12.37.0 term "" "" 0; done
for x in "buggy 2" "buggy 3"; do one 24 $x redis sidekiq-8.1.2 sidekiq-8.1.3 term "" "CHAOS_CAPSULES=2" 0; done
python3 tools/sleepcheck.py $OUT >> $S
echo DONE >> $S
