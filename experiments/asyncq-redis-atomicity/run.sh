#!/bin/sh
# Stress test behind the asyncq 0.2.0 vs 0.2.1 table in FINDINGS.md: kill a worker every 0.2 s
# for 120 s at 100 jobs/s (50 ms jobs), 2 seeds per version. Run from the repo root.
# Usage: experiments/asyncq-redis-atomicity/run.sh [out_dir]
set -u
OUT=${1:-results-atomicity}
D=experiments/asyncq-redis-atomicity
for v in 0.2.0 0.2.1; do
  B=$D/build-$v
  mkdir -p $B/src
  cp adapters/asyncq/src/main.rs $B/src/
  sed -e "s/name = \"chaos-adapter-asyncq\"/name = \"chaos-adapter-asyncq-$(echo $v | tr . _)\"/" \
      -e "s|asyncq = { git = .*|asyncq = \"=$v\"|" \
      -e "s|asyncq-redis = { git = .*|asyncq-redis = \"=$v\"|" \
      -e "s|asyncq-postgres = { git = .*|asyncq-postgres = \"=$v\"|" adapters/asyncq/Cargo.toml > $B/Cargo.toml
  cargo build -q --release --manifest-path $B/Cargo.toml || exit 1
done
for v in 0.2.0 0.2.1; do
  bin=$D/build-$v/target/release/chaos-adapter-asyncq-$(echo $v | tr . _)
  for s in 1 2; do
    CHAOS_MODE="asyncq-$v" python3 chaos.py --adapter "$bin" --backend redis --fault kill --seed $s \
      --rate 100 --work-ms 50 --faults 600 --fault-window 120 --workers 3 --concurrency 4 \
      --stuck-ms 10000 --drain 60 --out "$OUT" | grep "jobs="
  done
done
python3 - "$OUT" <<'PY'
import json, glob, sys, collections
t = collections.defaultdict(lambda: [0, 0, 0, 0, 0, []])
for f in sorted(glob.glob(sys.argv[1] + "/*.json")):
    r = json.load(open(f)); v = r["mode"]; g = t[v]
    g[0] += 1; g[1] += r["jobs_enqueued"]; g[2] += r["faults_injected"]; g[3] += len(r["result"]["lost"])
    g[4] += len(r["result"]["concurrent"])
    b = open(f.replace(".json", ".broker.txt")).read()
    g[5].append(sum(1 for l in b.splitlines() if l.startswith("asyncq:jobs:")))
print("| version | runs | jobs | kills | lost | concurrent | orphaned job hashes at end |")
print("|---|---|---|---|---|---|---|")
for v, g in sorted(t.items()):
    print(f"| {v} | {g[0]} | {g[1]:,} | {g[2]:,} | {g[3]} | {g[4]} | {', '.join(map(str, g[5]))} |")
PY
