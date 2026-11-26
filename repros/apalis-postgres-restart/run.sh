#!/bin/sh
# apalis-postgres 1.2.0: worker exits when Postgres restarts while a fetch/heartbeat query is in flight.
# Uses the queue-chaos apalis adapter. Usage (from repo root): repros/apalis-postgres-restart/run.sh [delay_s] [trials]
# The outcome depends on what the worker is doing at restart time; delay 3 or 6 s reproduces it reliably here.
set -u
DELAY=${1:-3}; TRIALS=${2:-3}
A=adapters/apalis/target/release/chaos-adapter-apalis
cargo build -q --release --manifest-path adapters/apalis/Cargo.toml || exit 1
export CHAOS_BACKEND=postgres CHAOS_URL=postgres://postgres:repro@127.0.0.1:5445/repro CHAOS_STUCK_MS=10000 CHAOS_CONCURRENCY=4
i=1; exits=0
while [ $i -le "$TRIALS" ]; do
  docker rm -f apalis-pg-repro >/dev/null 2>&1
  docker run -d --name apalis-pg-repro -e POSTGRES_PASSWORD=repro -e POSTGRES_DB=repro -p 5445:5432 postgres:16 >/dev/null
  until docker exec apalis-pg-repro pg_isready -U postgres >/dev/null 2>&1; do sleep 1; done; sleep 2
  $A enqueue 0 200 300
  $A work w0 >/dev/null 2>err.txt & P=$!
  sleep "$DELAY"; docker restart apalis-pg-repro >/dev/null; sleep 6
  if kill -0 $P 2>/dev/null; then echo "trial $i: worker alive"; kill $P; else exits=$((exits + 1)); echo "trial $i: worker EXITED: $(tail -1 err.txt)"; fi
  wait $P 2>/dev/null; i=$((i + 1))
done
docker rm -f apalis-pg-repro >/dev/null
echo "$exits/$TRIALS trials: worker exited"
