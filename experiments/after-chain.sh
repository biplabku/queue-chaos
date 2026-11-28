#!/bin/sh
# Waits for the afternoon chain (mutants DONE), then D12 historical, then D10 matrix overnight.
cd "$(dirname "$0")/.."
until grep -q "^DONE s1" results-mutants/summary.txt 2>/dev/null; do sleep 60; done
experiments/historical/run_historical.sh
experiments/run_d10.sh
