#!/bin/sh
# Usage: ./run.sh plain|monitor   (needs Docker)
set -u
MODE=${1:-plain}
docker rm -f apalis-repro-redis >/dev/null 2>&1
docker run -d --name apalis-repro-redis -p 6393:6379 redis:7.2 >/dev/null
sleep 2
cargo build -q --release || exit 1   # run from this directory
./target/release/apalis-redis-restart "$MODE" > out.txt 2> err.txt &
PID=$!
sleep 4
BEFORE=$(grep -c '^done' out.txt)
echo "processed before restart: $BEFORE"
docker restart apalis-repro-redis >/dev/null
echo "redis restarted"
WAIT=${WAIT:-12}
T=0
while [ $T -lt $WAIT ]; do
  sleep 10; T=$((T + 10))
  echo "  t=+${T}s processed_since_restart=$(( $(grep -c '^done' out.txt) - BEFORE )) restart_attempts=$(grep -c 'restarting' err.txt)"
done
AFTER=$(grep -c '^done' out.txt)
if kill -0 $PID 2>/dev/null; then ALIVE=yes; else ALIVE=no; fi
echo "processed ${WAIT}s after restart: $((AFTER - BEFORE))   process alive: $ALIVE"
echo "stderr:"; sed 's/^/  /' err.txt | sed -E 's/script: [0-9a-f]+, on //' | sort | uniq -c | sort -rn | head -5
kill $PID 2>/dev/null
[ "${KEEP:-0}" = 1 ] || docker rm -f apalis-repro-redis >/dev/null
