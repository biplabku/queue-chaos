# Examples

Copy-paste recipes. All commands run from the repo root and assume `queue-chaos` is installed
(`pip install git+https://github.com/biplabku/queue-chaos`); `python3 chaos.py` works the same without installing.
Docker must be running: queue-chaos starts and stops the broker container itself.

- [Setting up the bundled adapters](#setting-up-the-bundled-adapters)
- [One recipe per fault](#one-recipe-per-fault)
- [Realistic load](#realistic-load)
- [Poison jobs](#poison-jobs)
- [Comparing two configs (A/B)](#comparing-two-configs-ab)
- [Reading the results](#reading-the-results)
- [CI](#ci)
- [Running two experiments at once](#running-two-experiments-at-once)

## Setting up the bundled adapters

Each adapter has a small `adapter` wrapper script; set up its dependencies once.

| Language | Adapters | Setup |
|---|---|---|
| 🐍 Python | celery, dramatiq, huey, arq, procrastinate | `python3 -m venv adapters/celery/.venv && adapters/celery/.venv/bin/pip install -r adapters/celery/requirements.txt` |
| 🐍 Python | rq | `python3 -m venv adapters/rq/.venv && adapters/rq/.venv/bin/pip install rq redis` |
| 💎 Ruby | sidekiq, resque, good_job, solid_queue | `cd adapters/sidekiq && BUNDLE_PATH=vendor/bundle bundle install` (Ruby 3.x; set `RUBY=/path/to/ruby` if the one on PATH is older) |
| 🟩 Node | bullmq, pg-boss, graphile-worker, agenda | `npm install --prefix adapters/bullmq` |
| 🐹 Go | river, hibiken-asynq, faktory | `cd adapters/river && go build -o river-adapter .` (`asynq-adapter`, `faktory-adapter` for the others) |
| 💧 Elixir | oban | `cd adapters/oban && MIX_ENV=prod mix deps.get && MIX_ENV=prod mix compile` |
| 🦀 Rust | apalis, asyncq | `cargo build --release --manifest-path adapters/apalis/Cargo.toml`, adapter is `adapters/apalis/target/release/chaos-adapter-apalis` |

Check the setup with a baseline run. It must come back clean:

```bash
queue-chaos --adapter adapters/bullmq/adapter --backend redis --fault none
```

## One recipe per fault

```bash
A=adapters/rq/adapter

# 💥 worker crash: SIGKILL a random worker every 3 s, restart it
queue-chaos --adapter $A --backend redis --fault kill --fault-every 3 --seed 1

# 🛑 graceful shutdown: SIGTERM with a 1 s budget, then SIGKILL
queue-chaos --adapter $A --backend redis --fault term --grace-s 1 --seed 1

# ⏸️  stalled worker (GC pause, VM freeze): SIGSTOP for 15 s, longer than a 10 s lease
queue-chaos --adapter $A --backend redis --fault pause --pause-s 15 --stuck-ms 10000 --seed 1

# 🔁 broker restart
queue-chaos --adapter $A --backend redis --fault broker-restart --seed 1

# ✂️  network partition between workers and broker, 5 s each
queue-chaos --adapter $A --backend redis --fault partition --partition-s 5 --seed 1

# 💾 disk full (Postgres only): data dir on a 256 MB tmpfs, kept full for 10 s
queue-chaos --adapter adapters/river/adapter --backend postgres --fault diskfull --disk-mb 256 --diskfull-s 10 --seed 1

# 🕰️  clock skew on the broker; build the libfaketime image once first:
#    docker build -t qc-redis-faketime:7 -f docker/faketime/Dockerfile.redis docker/faketime
#    (postgres: -t qc-postgres-faketime:16 -f docker/faketime/Dockerfile.postgres)
queue-chaos --adapter $A --backend redis --fault clockskew --skew --skew-s 30,-30 --seed 1

# 🐢 slow Redis commands: hold every BRPOP reply 3 s, through a RESP proxy
queue-chaos --adapter $A --backend redis --fault cmdhold --hold 'BRPOP:3000' --seed 1
#    don't know which commands your queue uses? log them first:
queue-chaos --adapter $A --backend redis --fault cmdhold --discover --seed 1

# 🎲 random mix, reproducible by seed
queue-chaos --adapter $A --backend redis --fault mix --mix kill,pause,broker-restart,partition --seed 7
```

### Phase-triggered faults

```bash
# kill the worker 0-2 ms after a job prints END: the handler finished, the ack/finalize hasn't been written
queue-chaos --adapter $A --backend redis --fault kill --phase end --faults 3 --seed 1

# freeze the worker right after END for longer than the lease: its late ack races the re-run elsewhere
queue-chaos --adapter $A --backend redis --fault pause --phase end --pause-s 15 --stuck-ms 10000 --seed 1

# deploy while a job has just started: SIGTERM right after START, 1 s grace
queue-chaos --adapter $A --backend redis --fault term --phase start --grace-s 1 --long-every 4 --long-ms 8000 --seed 1
```

`--phase-delay-ms 50` shifts the fault a little later. If no matching event arrives within `--phase-timeout-s`
(5 s), the fault falls back to a random worker and the timeline gets a `PHASE_TIMEOUT` marker.

Same `--seed`, same fault schedule. Run seeds `1..N` to get a rate, not a single anecdote.

## Realistic load

By default all `--jobs` are enqueued up front. For a steady stream with long-running jobs mixed in:

```bash
queue-chaos --adapter adapters/sidekiq/adapter --backend redis --fault kill \
  --rate 20 --fault-window 30 --faults 3 \
  --long-every 50 --long-ms 6000 \
  --workers 3 --concurrency 4 --stuck-ms 10000 --drain 150 --seed 1
```

- `--rate 20`: 20 jobs/s for the whole `--fault-window`
- `--faults 3`: exactly 3 faults, one per equal slot of the window
- `--long-every 50 --long-ms 6000`: every 50th job runs 6 s, so faults hit jobs mid-run
- `--drain 150`: wait up to 150 s after the window for recovery (set it above your queue's recovery interval)
- `--supervise`: restart workers that exit on their own, like systemd or Kubernetes would

## Poison jobs

A poison job crashes its worker every time it runs. Every bundled adapter supports it through env vars:

```bash
CHAOS_POISON_EVERY=50 CHAOS_POISON=crash \
  queue-chaos --adapter adapters/oban/adapter --backend postgres --fault none --drain 150 --seed 1
```

`CHAOS_POISON=raise` throws an exception instead of killing the process. The question is whether the healthy
jobs that shared a process with the poison job still finish, and whether the poison job stops being retried.

## Comparing two configs (A/B)

To show a setting (or a patch) changes the outcome, run both on the same seeds and alternate them, so both
see the same machine conditions:

```bash
examples/ab-compare.sh adapters/celery/adapter ./celery-patched/adapter "--backend redis --fault partition" 10
```

It prints `lost`/`concurrent` totals per side. See [examples/ab-compare.sh](../examples/ab-compare.sh).

## Reading the results

Every run writes three files to `--out` (default `results/`):

| File | What's in it |
|---|---|
| `<tag>.json` | config, faults injected, verdict with the job ids for each class |
| `<tag>.events.tsv` | raw timeline: `START`/`END`/`CANCEL` per job, plus fault markers (`KILL`, `TERM`, `PAUSE`, `PARTITION_START`, ...) with job id -1 |
| `<tag>.broker.txt` | broker state dump at the end (keys, rows) |

Which jobs were lost, and what happened to job 17:

```bash
python3 -c "import json,sys; r=json.load(open(sys.argv[1]))['result']; print('lost:', r['lost'])" results/redis-kill-seed1-*.json
awk -F'\t' '$2 == 17 || $2 == -1' results/redis-kill-seed1-*.events.tsv   # job 17 plus fault markers (KILL, PAUSE, ...)
```

Summary over many runs, with 95% confidence intervals:

```bash
./run_matrix.sh 10 results && python3 report.py
```

Exit codes: `0` clean, `1` lost or concurrent jobs, `2` invalid run (nothing enqueued or completed; check the worker stderr).

## CI

- [examples/workflow.yml](../examples/workflow.yml): one fault on every PR plus a weekly run
- [examples/workflow-matrix.yml](../examples/workflow-matrix.yml): several faults in parallel jobs

Our own [selftest](../.github/workflows/selftest.yml) runs the Action on the RQ adapter.

## Running two experiments at once

Two runs on the same broker ports interfere. Give each one its own instance number, which shifts all ports by `100 x N`:

```bash
QC_INSTANCE=1 queue-chaos --adapter adapters/rq/adapter --backend redis --fault kill --out results-a &
QC_INSTANCE=2 queue-chaos --adapter adapters/huey/adapter --backend redis --fault kill --out results-b &
wait
```
