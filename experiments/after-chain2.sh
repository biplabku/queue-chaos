#!/bin/sh
# Waits for D11 (mutants DONE), then: D12 historical (+RQ multi-queue) -> harsh bug-hunt (5 seeds) -> D10 matrix.
cd "$(dirname "$0")/.."
until grep -q "^DONE s1" results-mutants/summary.txt 2>/dev/null; do sleep 60; done
experiments/historical/run_historical.sh
experiments/run_harsh.sh 1 5
experiments/run_d10.sh
