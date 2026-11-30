# Test your queue in 5 minutes

queue-chaos runs worker processes of your queue, kills or pauses them (or restarts the broker) while jobs run, and checks every job's execution history for lost jobs, duplicate completions and overlapping executions.

Needs: Python 3.8+, Docker (it starts the broker container itself).

    pip install git+https://github.com/biplabku/queue-chaos

## 1. Write an adapter

An adapter is an executable (any language) that wraps your queue. queue-chaos calls it two ways:

    adapter enqueue <start> <end> <work_ms>   # enqueue jobs with ids start..end-1, then exit
    adapter work <worker_id>                  # run a worker until killed

Environment variables set by queue-chaos:

| var | meaning |
|---|---|
| `CHAOS_URL` | broker URL (redis://..., postgres://..., ...) |
| `CHAOS_CONCURRENCY` | jobs a worker runs at once |
| `CHAOS_STUCK_MS` | your queue's stuck/visibility timeout; set it on the queue if it has one |
| `CHAOS_GRACE_MS` | graceful-shutdown budget after SIGTERM |

(`CHAOS_BACKEND` is also set, to the `--backend` name.)

Each job must sleep `work_ms` and write these lines to stdout, flushed, one per event, as `KIND job_id worker_id unix_ms`:

    START 17 w2 1764400000123
    END 17 w2 1764400000423

`CANCEL` (same format) means a running job was interrupted by a graceful shutdown and will be re-run. Optional; print it only if your queue does that.

Minimal example for RQ (`chaos/adapter`, `chmod +x`; the job function must live in an importable module, here `chaosjob.py` next to it):

```python
#!/usr/bin/env python3
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from redis import Redis
from rq import Queue, Retry, Worker
from chaosjob import chaos

conn = Redis.from_url(os.environ["CHAOS_URL"])
q = Queue("chaos", connection=conn)
if sys.argv[1] == "enqueue":
    start, end, work_ms = map(int, sys.argv[2:5])
    for i in range(start, end):
        q.enqueue(chaos, i, work_ms, retry=Retry(max=25))
elif sys.argv[1] == "work":
    os.environ["CHAOS_WORKER_ID"] = sys.argv[2]
    Worker([q], connection=conn).work(logging_level="WARNING")
```

and `chaosjob.py`:

```python
import os, time

def emit(kind, job_id):
    print(kind, job_id, os.environ.get("CHAOS_WORKER_ID", ""), int(time.time() * 1000), flush=True)

def chaos(job_id, work_ms):
    emit("START", job_id)
    time.sleep(work_ms / 1000)
    emit("END", job_id)
```

`adapters/rq` and the other adapters in the repo are complete versions (graceful shutdown, retry/stuck settings).

## 2. Run it locally

    queue-chaos --adapter ./chaos/adapter --backend redis --fault kill --seed 1

Backends: redis, postgres, mongo, faktory. Faults: none, kill, term, pause, broker-restart, partition, diskfull, clockskew, clockjump, cmdhold, mix (recipes in [EXAMPLES.md](EXAMPLES.md)). `queue-chaos --help` lists the rest. Results (events, broker dump, JSON) go to `results/`.

Output is one line per run:

    redis-kill-seed1-1795975890: jobs=200 faults=6 completed_once=200 lost=0 dup_complete=0 dup_unexplained=0 concurrent=0 lease_overlap=0 redelivered=0 worker_exits=0

How to read it: `lost`, `concurrent` and `dup_unexplained` are failures (the exit code is 1 for lost/concurrent; dup_unexplained is only in the output and JSON). `redelivered` and `lease_overlap` are expected under at-least-once delivery and are reported, not counted as bugs. Exit code 2 means the run was invalid (nothing enqueued or completed); check the worker stderr.

## 3. Run it in CI

```yaml
jobs:
  chaos:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - run: pip install -r requirements.txt
      - uses: biplabku/queue-chaos@v1.0.0rc1
        with:
          adapter: ./chaos/adapter
          broker: redis
          fault: kill
          seeds: 3
```

The action installs queue-chaos, runs seeds 1..N, uploads `queue-chaos-results/` as an artifact and fails the job on any lost, concurrent or dup_unexplained job. Inputs: `adapter`, `broker`, `fault`, `seeds`, `duration` (seconds of fault injection), `extra-args`. A full file is in `examples/workflow.yml`.
