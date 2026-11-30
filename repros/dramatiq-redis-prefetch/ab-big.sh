#!/bin/bash
# interleaved: all-defaults broker vs queue-chaos adapter config (heartbeat_timeout 10 s, maintenance every command)
cd "$(dirname "$0")"; : > big-summary.txt
for i in $(seq 1 20); do for v in defaults adapter; do A=./ad-defaults/adapter; [ $v = adapter ] && A=../../adapters/dramatiq/adapter
  A=$A NJOBS=600 WORK_MS=300 RESTARTS=10 GAP_S=2 TAIL_S=90 ./run.sh big-$v-$i >/dev/null 2>&1
  echo "$v t$i: $(grep -E '^ENDS' out-big-$v-$i.txt) stranded_acks=$(grep -E '^KEY .*__acks__' out-big-$v-$i.txt | awk '{s+=$4} END{print s+0}')" >> big-summary.txt
done; done; echo DONE >> big-summary.txt
