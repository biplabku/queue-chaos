#!/bin/bash
cd "$(dirname "$0")"; : > defaults-summary.txt
for i in $(seq 1 10); do A=./ad-defaults/adapter NJOBS=600 WORK_MS=300 RESTARTS=10 GAP_S=2 TAIL_S=90 ./run.sh def-$i >/dev/null 2>&1
  echo "defaults t$i: $(grep -E '^ENDS' out-def-$i.txt) stranded_acks=$(grep -E '^KEY .*__acks__' out-def-$i.txt | awk '{s+=$4} END{print s+0}') conn_errors=$(grep -c 'connection error' w1.err)" >> defaults-summary.txt; done
echo DONE >> defaults-summary.txt
