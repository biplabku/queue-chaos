#!/bin/bash
# Run the slow-consumer class alone (no other harness instance) once D10 and the disk class finish.
cd "$(dirname "$0")/.."
while pgrep -f 'run_d10.sh|run_resource.sh disk' >/dev/null; do sleep 60; done
QC_INSTANCE=0 experiments/run_resource.sh slow
