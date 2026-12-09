#!/bin/bash
# Same as ab-defaults.sh, on the fixed fork. DRAMATIQ_FORK_VENV=<fork>/.venv ./ab-fix.sh
cd "$(dirname "$0")"; : > fix-summary.txt
for i in $(seq 1 10); do A=./ad-fix/adapter NJOBS=600 WORK_MS=300 RESTARTS=10 GAP_S=2 TAIL_S=90 ./run.sh fix-$i >/dev/null 2>&1
  echo "fix t$i: $(grep -E '^ENDS' out-fix-$i.txt) dup_starts=$(grep '^START' out-fix-$i.txt | awk '{print $2}' | sort | uniq -d | wc -l | tr -d ' ') stranded_acks=$(grep -E '^KEY .*__acks__' out-fix-$i.txt | awk '{s+=$4} END{print s+0}') conn_errors=$(grep -c 'connection error' w1.err) requeued=$(grep -c 'never handed out' w1.err)" >> fix-summary.txt; done
echo DONE >> fix-summary.txt
