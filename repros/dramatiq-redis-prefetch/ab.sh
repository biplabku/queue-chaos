#!/bin/bash
cd "$(dirname "$0")"
for i in 1 2 3 4 5 6 7 8; do for v in stock patched; do A=../../adapters/dramatiq/adapter; [ $v = patched ] && A=./ad-patched
  A=$A NJOBS=600 WORK_MS=300 RESTARTS=10 GAP_S=2 TAIL_S=90 ./run.sh ab-$v-$i >/dev/null 2>&1
  echo "$v t$i: $(grep -E '^ENDS' out-ab-$v-$i.txt) stranded_acks=$(grep -E '^KEY .*__acks__' out-ab-$v-$i.txt | awk '{s+=$4} END{print s+0}') conn_errors=$(grep -c 'connection error' w1.err)" >> ab-summary.txt
done; done
echo DONE >> ab-summary.txt
