#!/bin/bash
# Poison-job class. Usage: run_poison.sh <crash|raise> <seeds> [queues...]  (instance QC_INSTANCE, default 2)
# Poison ids: id % 50 == 48. Property: poison job reaches a terminal failed/dead state after the documented max
# attempts and stops killing workers; healthy jobs all complete.
cd "$(dirname "$0")/.."; export QC_INSTANCE=${QC_INSTANCE:-2} CHAOS_POISON_EVERY=50 CHAOS_POISON=$1; SEEDS=$2; shift 2
OUT=results-poison/$CHAOS_POISON; mkdir -p $OUT; S=$OUT/summary.txt
K="--fault none --rate 5 --fault-window 60 --drain 150 --supervise"
spec() { case $1 in
  bullmq) echo "--adapter adapters/bullmq/adapter";; sidekiq) echo "--adapter adapters/sidekiq/adapter";;
  celery) echo "--adapter adapters/celery/adapter";; rq) echo "--adapter adapters/rq/adapter --workers 6 --concurrency 1";;
  dramatiq|huey|resque|arq) echo "--adapter adapters/$1/adapter";; asynq) echo "--adapter adapters/hibiken-asynq/adapter";;
  apalis-redis) echo "--adapter adapters/apalis/target/release/chaos-adapter-apalis";;
  apalis-pg) echo "--adapter adapters/apalis/target/release/chaos-adapter-apalis --backend postgres";;
  faktory) echo "--adapter adapters/faktory/adapter --backend faktory";; agenda) echo "--adapter adapters/agenda/adapter --backend mongo";;
  *) echo "--adapter adapters/$1/adapter --backend postgres";; esac; }
for q in "$@"; do for sd in $(seq 1 $SEEDS); do D=$OUT/$q/s$sd; mkdir -p $D
  E=""; [ $q = celery ] && E="CHAOS_MODE=reliable"
  line=$(env $E python3 chaos.py $(spec $q) $K --seed $sd --out $D 2>&1 | grep -o 'jobs=.*')
  ev=$(ls $D/*.events.tsv 2>/dev/null | head -1)
  ps=$(awk -F'\t' '$1=="START" && $2%50==48 {c[$2]++} END{mn=1e9;mx=0;for(k in c){if(c[k]<mn)mn=c[k];if(c[k]>mx)mx=c[k]} n=length(c); printf "poison_ids=%d starts_min=%d starts_max=%d", n, (n?mn:0), mx}' "$ev")
  hl=$(awk -F'\t' '$1=="START"{s[$2]=1} $1=="END"{e[$2]=1} END{n=0;for(k in s) if(k%50!=48 && !(k in e)) n++; print "healthy_unfinished=" n}' "$ev")
  echo "$q s$sd $line $ps $hl" >> $S; done; done
