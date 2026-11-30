#!/bin/bash
# dramatiq RedisBroker: messages prefetched by a live worker are stranded after a Redis restart.
# 1 worker process (4 threads -> prefetch 8), 40 jobs x 3 s, one `docker restart` of Redis, then wait.
A=${A:-../../adapters/dramatiq/adapter}; P=${PORT:-56380}; N=qc-dramatiq-pf
docker rm -f $N >/dev/null 2>&1; docker run -d --name $N -p $P:6379 redis:7.2 >/dev/null; sleep 1
export CHAOS_URL=redis://127.0.0.1:$P CHAOS_CONCURRENCY=4 CHAOS_GRACE_MS=3000 CHAOS_STUCK_MS=${STUCK_MS:-10000}
OUT=out-${1:-1}.txt; : > $OUT
$A work w1 >> $OUT 2>w1.err & W=$!
sleep 3; $A enqueue 0 ${NJOBS:-40} ${WORK_MS:-3000}; sleep ${D:-2}
for r in $(seq ${RESTARTS:-1}); do echo "RESTART $(date +%s)" >> $OUT; docker restart $N >/dev/null; echo "UP $(date +%s)" >> $OUT; sleep ${GAP_S:-4}; done
sleep ${TAIL_S:-120}
ends=$(grep -c '^END' $OUT); echo "ENDS $ends/${NJOBS:-40}" >> $OUT
docker exec $N redis-cli --scan --pattern 'dramatiq:*' | while read k; do t=$(docker exec $N redis-cli type $k); case $t in zset) n=$(docker exec $N redis-cli zcard $k);; set) n=$(docker exec $N redis-cli scard $k);; hash) n=$(docker exec $N redis-cli hlen $k);; list) n=$(docker exec $N redis-cli llen $k);; *) n=-;; esac; echo "KEY ${k%%.*-*} $t $n" | sed 's/__acks__\.[^ ]*/__acks__.<worker>.chaos/'; done >> $OUT
kill -TERM $W; wait $W 2>/dev/null; docker rm -f $N >/dev/null
