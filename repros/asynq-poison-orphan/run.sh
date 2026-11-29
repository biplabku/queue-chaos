#!/bin/bash
# asynq: healthy tasks running in a worker process that crashes (poison task) - are they recovered?
# 1 worker process, concurrency 4. Jobs 0,1,3 healthy (WORK_MS), job 2 crashes the process.
A=${A:-../../adapters/hibiken-asynq/adapter}; P=${PORT:-56379}; N=qc-asynq-orphan
docker rm -f $N >/dev/null 2>&1; docker run -d --name $N -p $P:6379 redis:7 >/dev/null; sleep 1
export CHAOS_URL=redis://127.0.0.1:$P CHAOS_CONCURRENCY=4 CHAOS_GRACE_MS=3000 CHAOS_POISON_EVERY=4 CHAOS_POISON=crash
OUT=out-${1:-1}.txt; : > $OUT
( end=$((SECONDS+${T:-200})); while [ $SECONDS -lt $end ]; do $A work w1 >> $OUT 2>>w.err; echo "EXIT $(date +%s)" >> $OUT; sleep 1; done ) & S=$!
sleep 2; $A enqueue 0 4 ${WORK_MS:-5000}
sleep ${T:-200}; kill $S 2>/dev/null; pkill -f "hibiken-asynq.*work w1" 2>/dev/null; wait 2>/dev/null
echo "== redis keys"; docker exec $N redis-cli --scan --pattern 'asynq:*' | sort | while read k; do t=$(docker exec $N redis-cli type $k); case $t in zset) n=$(docker exec $N redis-cli zcard $k);; list) n=$(docker exec $N redis-cli llen $k);; set) n=$(docker exec $N redis-cli scard $k);; *) n=-;; esac; echo "$k $t $n"; done | grep -v ':t:' 
docker rm -f $N >/dev/null
