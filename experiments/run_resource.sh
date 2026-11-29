#!/bin/bash
# Resource-fault class (2026-11-29). Usage: run_resource.sh disk|slow  (disk on QC_INSTANCE=1, slow on QC_INSTANCE=3)
cd "$(dirname "$0")/.."; OUT=results-resource; mkdir -p $OUT; S=$OUT/summary.txt
run() { cls=$1; q=$2; envs=$3; shift 3; for sd in 1 2 3 4 5; do D=$OUT/$cls/$q/s$sd; mkdir -p $D
  echo "$cls $q s$sd $(env $envs python3 chaos.py "$@" --seed $sd --out $D 2>&1 | grep -o 'jobs=.*') ferr=$(grep -c '^FAULT_ERROR' $D/*.events.tsv 2>/dev/null) enq_retry=$(grep -c '^ENQ_RETRY' $D/*.events.tsv 2>/dev/null)" >> $S; done; }
if [ "$1" = disk ]; then export QC_INSTANCE=1
  # Postgres disk full: 6 fills of 8 s in 60 s, steady load, long jobs > nothing (pure resource fault)
  K="--backend postgres --disk-mb 256 --diskfull-s 8 --fault diskfull --faults 6 --fault-window 60 --rate 20 --stuck-ms 6000 --long-every 30 --long-ms 4000 --drain 180 --supervise"
  run disk river "X=1" --adapter adapters/river/adapter $K
  run disk good_job "X=1" --adapter adapters/good_job/adapter $K
  run disk solid_queue "X=1" --adapter adapters/solid_queue/adapter $K
  run disk oban "X=1" --adapter adapters/oban/adapter $K
  run disk pg-boss "X=1" --adapter adapters/pg-boss/adapter $K
  run disk graphile-worker "X=1" --adapter adapters/graphile-worker/adapter $K
  run disk apalis-pg "X=1" --adapter adapters/apalis/target/release/chaos-adapter-apalis $K
fi
if [ "$1" = slow ]; then export QC_INSTANCE=${QC_INSTANCE:-3}
  # Slow consumer: CPU-bound long jobs (8 s) > stuck/lock timeout (3 s), no injected faults.
  # Load must stay below capacity: 3 workers, demand = rate x (0.9x0.3 + 0.1x8) = 1.07 CPU-s/s at rate 1 (~35%).
  # (First attempt at rate 20 was ~7x over capacity: backlog, not correctness; archived slow-invalid-overload-rate20.)
  K="--fault none --rate 1 --fault-window 180 --stuck-ms 3000 --long-every 10 --long-ms 8000 --drain 180 --supervise"
  run slow bullmq "CHAOS_JOB=cpu" --adapter adapters/bullmq/adapter $K
  run slow arq "CHAOS_JOB=cpu" --adapter adapters/arq/adapter $K
  run slow sidekiq "CHAOS_JOB=cpu" --adapter adapters/sidekiq/adapter $K
  run slow good_job "CHAOS_JOB=cpu" --adapter adapters/good_job/adapter --backend postgres $K
fi
