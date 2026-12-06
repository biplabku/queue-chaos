#!/bin/sh
# Option 1 gate (PHASE-GATE.md, pre-registered 2026-12-06). Usage: run_phase_gate.sh   (starts both lanes, waits)
cd "$(dirname "$0")/../.."
W=experiments/historical/work; OUT=results-phase-gate; mkdir -p $OUT
R="--rate 20 --faults 3 --workers 3 --concurrency 4 --stuck-ms 10000 --pause-s 15 --fault-window 30 --drain 90"
TERM="--grace-s 2 --long-every 4 --long-ms 8000"; LK="CHAOS_LIMIT_KEYS=4"
# row N BACKEND BUGGY FIXED TRIGGER "EXTRA" "ENV" KEYCHECK  (lane = QC_INSTANCE, summary per lane)
row() { n=$1; be=$2; bd=$3; fd=$4; trig=$5; ex=$6; ev=$7; kc=$8; S=$OUT/summary-lane$QC_INSTANCE.txt
  [ $trig = term ] && ex="$TERM $ex"
  for pair in buggy:$bd fixed:$fd; do k=${pair%%:*}; d=${pair#*:}
    for ph in start end; do for s in 1 2 3; do tag=row$n-$k-$ph-s$s; D=$OUT/$tag; mkdir -p $D
      r=$(env $ev python3 chaos.py --adapter $W/$d/adapter --backend $be $R --fault $trig --phase $ph $ex --seed $s --out $D 2>&1 | grep -o 'jobs=.*')
      [ "$kc" = 1 ] && r="$r keycheck: $(python3 tools/keycheck.py 4 $D 2>&1 | grep -o 'overlaps=[0-9]*')"
      echo "$tag $r" >> $S; done; done; done; }
laneA() { export QC_INSTANCE=9
  row 2 mongo agenda-6.2.5-pr1825 agenda-6.2.6-pr1825 term "" "" 0
  row 3 mongo agenda-6.2.5-pr1825 agenda-6.2.6-pr1825 kill "" "" 0
  row 4 mongo agenda-6.2.7-pr1825 agenda-6.2.8-pr1825 term "" "" 0
  row 6 postgres solid_queue-1.6.0 solid_queue-1.7.0 term "" "" 0
  row 7 postgres solid_queue-1.4.0 solid_queue-1.5.0 kill "" "$LK" 1
  row 9 postgres solid_queue-1.7.1 solid_queue-1.7.2 pause "" "$LK" 1; }
laneB() { export QC_INSTANCE=10
  row 10 postgres solid_queue-1.7.0 solid_queue-1.7.1 term "" "" 0
  row 14 postgres pg-boss-12.36.0 pg-boss-12.37.0 term "" "" 0
  row 15 redis rq-2.12.0 rq-3.0.0 term "" "CHAOS_RQ_SCHEDULER=1" 0
  row 20 redis arq-0.25.0 arq-0.26.0 term "" "" 0
  row 22 postgres oban-2.24.0 oban-2.24.1 pause "" "" 0; }
echo "start $(date '+%F %T')" > $OUT/STATUS
laneA & laneB & wait
python3 tools/sleepcheck.py $OUT > $OUT/sleepcheck.txt
echo "done $(date '+%F %T')" >> $OUT/STATUS
