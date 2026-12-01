#!/bin/sh
# Linux replication of selected D10 cells (same flags and seeds as experiments/run_d10.sh).
# Usage: experiments/run_linux_replication.sh <queue>. Output results-linux/<queue>/<cell>/, summary.txt.
cd "$(dirname "$0")/.."
q=$1; OUT=results-linux; mkdir -p $OUT; S=$OUT/summary.txt
case $q in
  sidekiq)         A="--adapter adapters/sidekiq/adapter";                        F="none kill partition";;
  arq)             A="--adapter adapters/arq/adapter";                            F="none broker-restart partition";;
  graphile-worker) A="--adapter adapters/graphile-worker/adapter --backend postgres"; F="none broker-restart term";;
  huey)            A="--adapter adapters/huey/adapter";                           F="none kill";;
  river)           A="--adapter adapters/river/adapter --backend postgres";       F="none kill broker-restart";;
  *) echo "unknown queue $q"; exit 2;;
esac
W="--workers 3 --concurrency 4"
C="$A --rate 20 --faults 3 $W --stuck-ms 10000 --pause-s 15 --fault-window 30 --drain 150"
L="$A --faults 3 $W --stuck-ms 10000 --fault-window 30 --drain 150 --jobs 400 --long-every 4 --long-ms 8000"
run() { tag=$1; shift; D=$OUT/$q/$tag; mkdir -p $D
  echo "$q $tag $(python3 chaos.py "$@" --out $D 2>&1 | grep -o 'jobs=.*')" | tee -a $S; }
for f in $F; do
  case $f in
    none) for s in 1 2; do run none-s$s $C --fault none --seed $s; done;;
    term) for g in 5 1; do for s in 1 2; do run term-long-g$g-s$s $L --fault term --grace-s $g --seed $s; done; done;;
    *)    for s in 1 2 3; do run $f-s$s $C --fault $f --seed $s; done;;
  esac
done
exit 0
