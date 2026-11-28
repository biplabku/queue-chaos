#!/bin/sh
# Smoke validation of the `term` (graceful shutdown / cancellation) fault on apalis-redis 1.2.
# A: grace 0.5s < work 2s -> in-flight jobs cancelled. B: grace 5s > work -> control (drain, no cancel). C: no fault.
cd "$(dirname "$0")/../.."
AD=adapters/apalis/target/release/chaos-adapter-apalis
O=experiments/cancel-smoke
COMMON="--adapter $AD --backend redis --work-ms 2000 --rate 5 --fault-window 20 --faults 4 --drain 40 --seed 1"
python3 -I chaos.py $COMMON --fault term --grace-s 0.5 --out $O/A-grace0.5 2>&1 | tail -3
python3 -I chaos.py $COMMON --fault term --grace-s 5 --out $O/B-grace5 2>&1 | tail -3
python3 -I chaos.py $COMMON --fault none --out $O/C-none 2>&1 | tail -3
