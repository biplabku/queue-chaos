#!/bin/bash
# graphile-worker: jobs aborted by a graceful shutdown (gracefulShutdownAbortTimeout) - are they failed & retried, or left locked?
# Uses the queue-chaos adapter (run({connectionString}), awaits runner.promise; on SIGTERM: await runner.stop() then process.exit(0)).
A=${A:-../../adapters/graphile-worker/adapter}; P=${PORT:-55491}; N=qc-gwshut
docker rm -f $N >/dev/null 2>&1
docker run -d --name $N -e POSTGRES_PASSWORD=chaos -e POSTGRES_DB=chaos -p $P:5432 postgres:16 >/dev/null
until docker exec $N pg_isready -U postgres -q 2>/dev/null; do sleep 0.5; done; sleep 2
export CHAOS_URL=postgres://postgres:chaos@127.0.0.1:$P/chaos CHAOS_CONCURRENCY=4 CHAOS_GRACE_MS=${GRACE_MS:-1000}
OUT=out-${1:-1}.txt; : > $OUT
$A work w1 >> $OUT 2>w1.err & W=$!
sleep 4; $A enqueue 0 4 8000; sleep 2
kill -TERM $W; wait $W; echo "W1_EXIT $?" >> $OUT
q() { docker exec $N psql -U postgres -d chaos -Atc "select id, attempts, locked_at is not null as locked, round(extract(epoch from run_at-now())) as run_in_s, left(coalesce(last_error,''),40) from graphile_worker._private_jobs order by id" ; }
echo "== after shutdown" >> $OUT; q >> $OUT
$A work w2 >> $OUT 2>w2.err & W=$!; sleep ${T2:-30}; kill -TERM $W; wait $W
echo "== after second worker ran ${T2:-30}s" >> $OUT; q >> $OUT
docker rm -f $N >/dev/null
