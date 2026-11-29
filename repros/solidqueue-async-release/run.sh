#!/bin/bash
# Generic Postgres-restart repro (queue-chaos adapters). Solid Queue case: see README.md for the exact command.
# Starts Postgres 16 in Docker, worker process(es), enqueues long + short jobs, restarts Postgres, counts STARTs.
set -u
A=${ADAPTER:-../../adapters/solid_queue/adapter}; P=${PORT:-55490}; N=qc-sqrepro
docker rm -f $N >/dev/null 2>&1
docker run -d --name $N -e POSTGRES_PASSWORD=chaos -e POSTGRES_DB=chaos -p $P:5432 postgres:16 >/dev/null
until docker exec $N pg_isready -U postgres -q 2>/dev/null; do sleep 0.5; done; sleep 2
export CHAOS_URL=postgres://postgres:chaos@127.0.0.1:$P/chaos CHAOS_CONCURRENCY=4 CHAOS_GRACE_MS=3000 CHAOS_STUCK_MS=${CHAOS_STUCK_MS:-60000}
OUT=out-${1:-1}.txt; : > $OUT
$A work w1 >> $OUT 2>w1.err & W1=$!
if [ "${WORKERS:-2}" = 2 ]; then $A work w2 >> $OUT 2>w2.err & W2=$!; else W2=; fi
sleep 6; $A enqueue 0 ${NLONG:-4} ${WORK_MS:-8000}; [ -n "${SHORT_MS:-}" ] && $A enqueue ${NLONG:-4} $(( ${NLONG:-4} + ${NSHORT:-2} )) $SHORT_MS
if [ "${NORESTART:-0}" = 1 ]; then sleep ${D:-2}; else sleep $(( ${D:-2} - 2 )); echo "RESTART $(python3 -c "import time;print(int(time.time()*1000))")" >> $OUT; docker restart $N >/dev/null; echo "UP $(python3 -c "import time;print(int(time.time()*1000))")" >> $OUT; fi
sleep ${TAIL_S:-20}; kill -TERM $W1 $W2 2>/dev/null; wait
docker rm -f $N >/dev/null
echo "starts per job:"; awk '$1=="START"{c[$2]++} END{for(k in c) printf "job %s: %d\n",k,c[k]}' $OUT | sort
