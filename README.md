# queue-chaos

[![selftest](https://github.com/biplabku/queue-chaos/actions/workflows/selftest.yml/badge.svg)](https://github.com/biplabku/queue-chaos/actions/workflows/selftest.yml)
[![pypi](https://img.shields.io/pypi/v/queue-chaos?color=3776AB)](https://pypi.org/project/queue-chaos/)
![python](https://img.shields.io/badge/python-3.8%2B-3776AB?logo=python&logoColor=white)
![deps](https://img.shields.io/badge/orchestrator%20deps-stdlib%20only-success)
![queues](https://img.shields.io/badge/queues-19-orange)
![license](https://img.shields.io/badge/license-MIT%20%7C%20Apache--2.0-blue)

Fault-injection checker for background job queues. It runs your queue's real workers against a real broker in
Docker, breaks things on purpose (kills workers, restarts Redis/Postgres, cuts the network, fills the disk, skews
the clock...) and then checks every single job: did it run? did it run twice? did two workers run it at the same time?

**Test your own Celery or RQ app in one command** (no glue code; it keeps your settings and swaps in a throwaway broker):

```bash
pip install queue-chaos
queue-chaos check celery --app proj.celery:app --quick
```

![queue-chaos check: default Celery settings lose jobs on a worker kill; acks_late + reject_on_worker_lost fixes it](https://raw.githubusercontent.com/biplabku/queue-chaos/main/docs/img/demo.gif)

In CI it's one step ([action](action.yml), [presets](docs/PRESETS.md)):

```yaml
- uses: biplabku/queue-chaos@v1.1.1
  with: { preset: celery, app: proj.celery:app, quick: "true" }
```

For any other queue, write a small adapter (below); 19 are included to copy from.

```text
$ queue-chaos --adapter adapters/sidekiq/adapter --backend redis --fault kill \
    --rate 20 --faults 3 --fault-window 30 --drain 150 --stuck-ms 10000 --seed 3
redis-kill-seed3-1795924693: jobs=600 faults=3 completed_once=589 lost=11 dup_complete=0 dup_unexplained=0 concurrent=0 lease_overlap=0 redelivered=0 worker_exits=0
```

That one says Sidekiq (OSS, BasicFetch) lost 11 of 600 jobs when 3 workers were SIGKILLed, which is
[documented](https://github.com/sidekiq/sidekiq/wiki/Reliability) behaviour. Other runs found real bugs; see
[upstream](#bugs-found-so-far).

## How it works

```mermaid
flowchart LR
    O["queue-chaos<br/>(orchestrator)"] -- "enqueue 1 600 300" --> A1["adapter<br/>enqueue"]
    O -- "spawn N x work" --> W["adapter workers<br/>(your queue's real worker code)"]
    A1 --> B[("broker in Docker<br/>Redis / Postgres / Mongo / Faktory")]
    W <--> B
    F{{"fault injector<br/>kill · pause · term · restart<br/>partition · disk full · clock · cmdhold"}} -. breaks .-> W
    F -. breaks .-> B
    W -- "START / END lines" --> L["event log<br/>.events.tsv"]
    L --> C["checker"] --> V["verdict<br/>.json + exit code"]
    style O fill:#4f46e5,color:#fff
    style F fill:#dc2626,color:#fff
    style C fill:#059669,color:#fff
    style V fill:#059669,color:#fff
    style B fill:#f59e0b,color:#000
```

An adapter is a small program (any language) that speaks a line protocol: `enqueue` some jobs, or `work` forever
and print `START`/`END` for each job. queue-chaos never talks to your queue directly, so anything with a
worker process can be tested.

## Quick start

Needs Docker and Python 3.8+.

```bash
pip install queue-chaos                                      # gives the queue-chaos command
git clone https://github.com/biplabku/queue-chaos && cd queue-chaos

# set up one adapter (RQ here), then run a baseline and a fault
python3 -m venv adapters/rq/.venv && adapters/rq/.venv/bin/pip install rq redis
queue-chaos --adapter adapters/rq/adapter --backend redis --fault none
queue-chaos --adapter adapters/rq/adapter --backend redis --fault kill --seed 1
```

Exit code is `1` if any job was lost or ran concurrently, so it drops into CI as is.
More recipes: **[docs/EXAMPLES.md](docs/EXAMPLES.md)**. Writing an adapter for your own queue:
**[docs/QUICKSTART.md](docs/QUICKSTART.md)**.

## Test your own app (presets)

For Celery and rq you do not have to write an adapter. Point `check` at your app; it runs a no-fault baseline and
each fault with a few seeds against a throwaway broker container and prints a verdict per fault (about 5 minutes).
Install queue-chaos in the same environment as your app (Celery or rq and their broker client must be importable).

```bash
queue-chaos check celery --app myproj.celery:app --quick                       # 1 seed per fault
queue-chaos check celery --app myproj.celery:app --broker rabbitmq --faults kill,term,broker-restart --seeds 3
queue-chaos check celery --app myproj.celery:app --env DJANGO_SETTINGS_MODULE=myproj.settings --pre-import django
queue-chaos check rq --app jobs:queue --retry 3 --job-timeout 60 --json out.json --junit out.xml
```

Your own settings (acks_late, prefetch, visibility_timeout, ...) are kept; only the broker URL is replaced.
Exit code `1` means a lost, unexplained-duplicate or concurrent job; plain duplicates are reported, not failed.
Try it on [`examples/celery-app`](examples/celery-app) and [`examples/rq-app`](examples/rq-app).
Flags and details: **[docs/PRESETS.md](docs/PRESETS.md)**.

## Faults

| `--fault` | What happens | Useful flags |
|---|---|---|
| `none` | baseline, must report zero problems | |
| `kill` | SIGKILL a random worker, then restart it | `--fault-every`, `--faults` |
| `term` | SIGTERM (graceful shutdown) with a deadline | `--grace-s`, `--term-scope group\|main` (whole process group, like systemd; or main process only, like `docker stop`) |
| `pause` | SIGSTOP a worker longer than its lease, then SIGCONT | `--pause-s`, `--stuck-ms` |
| `broker-restart` | `docker restart` the broker container | |
| `partition` | cut workers off from the broker for a while | `--partition-s` |
| `diskfull` | fill the Postgres data dir (tmpfs) | `--disk-mb`, `--diskfull-s` |
| `clockskew` / `clockjump` | shift the broker's clock (libfaketime) | `--skew --skew-s` |
| `cmdhold` | delay chosen Redis commands through a RESP proxy | `--hold 'BRPOP:3000'`, `--discover` |
| `mix` | random mix of the above, seeded | `--mix kill,pause,broker-restart` |

Add `--phase start` or `--phase end` to `kill`, `term` or `pause` to fire each fault on the worker that just printed
the next `START` (mid-job) or `END` (handler done, ack not written yet) instead of a random worker. That's where
lost acks and unfinished shutdown writes hide.

Poison jobs (a job that crashes its worker every time) are switched on in the adapter with
`CHAOS_POISON_EVERY=50 CHAOS_POISON=crash`.

## What is checked

| Result | Meaning | Fails the run? |
|---|---|---|
| `lost` | job never completed | ❌ yes |
| `concurrent` | two executions overlapped while both workers were alive | ❌ yes |
| `dup_unexplained` | completed twice and nothing happened to the first worker | ⚠️ investigate (fails the Action) |
| `dup_complete` | completed more than once | ℹ️ allowed under at-least-once |
| `lease_overlap` | overlap because a paused worker outlived its lease | ℹ️ inherent to leases |
| `redelivered` | re-run after its worker was killed | ✅ expected |
| `lost_by_contract` | with `--contract at-most-once`: started on a worker that was then killed or exited, never completed (the loss the queue documents) | ℹ️ allowed by the contract |

Tell the checker your queue's documented guarantee with `--contract at-most-once` (default `at-least-once`).
Only jobs that **started** on a worker that then died move to `lost_by_contract`; jobs that never started stay `lost`.
The guarantees used in the study, with the doc quotes, are in [docs/contracts.json](docs/contracts.json).

### How duplicates are classified

Every completed run of a job is one `START` ... `END` pair in the event log. A job with two or more `END`s is a
`dup_complete`. Under at-least-once delivery that's allowed, so on its own it never fails a run.

A duplicate is **explained** (stays only in `dup_complete`) when, for each pair of consecutive completed runs, at least
one of these happened between the first run's `START` and the second run's `START`:

- the first run's worker was killed, exited or paused (its ack may never have reached the broker);
- a broker-side event: restart, partition start/end, disk full/free, clock skew/jump;
- the second run's worker was paused in that window or within one lease (`--stuck-ms`) before it (it ran a stale claim);
- either run's worker came out of a pause longer than the lease just before that run started.

Jobs whose enqueue was retried by the harness (`ENQ_RETRY`) are excluded, since a second copy really exists.
If none of these applies, the job is also a **`dup_unexplained`**: something ran it twice and the harness can't point
at a fault. Treat it as a lead and read the timeline (`awk -F'\t' '$2 == <id> || $2 == -1' <tag>.events.tsv`).

Known limits: broker events count only at the moment they happen. A job whose two runs both fall inside one
disk-full window shows as unexplained even though the failed completion write explains it. Overlap uses the same
rule: a run without `END` or `CANCEL` counts as running until its worker's `KILL`/`EXIT` is logged.

`concurrent` vs `lease_overlap`: two runs of a job overlap in time (a run lasts from `START` to `END`, or to its
worker's kill/exit, or to the end of the run). If one of the workers was paused or partitioned for longer than the
lease, the overlap is `lease_overlap` (expected for lease-based queues). Otherwise it is `concurrent`, which fails the run.

Also reported: `recov_p50_ms` / `recov_max_ms` (time from a worker's death to the next start of its unfinished job),
`late_starts` (jobs whose first start came more than 30 s after the last fault, i.e. stranded and picked up late),
and when jobs are lost, the non-empty broker keys where they may be stranded.

Each run writes `<out>/<tag>.events.tsv` (raw timeline) and `<out>/<tag>.json` (config + verdict).

## Supported queues

| Queue | Language | Broker | Adapter |
|---|---|---|---|
| Celery 5.4 | Python | Redis | [`adapters/celery`](adapters/celery) |
| RQ | Python | Redis | [`adapters/rq`](adapters/rq) |
| Dramatiq | Python | Redis | [`adapters/dramatiq`](adapters/dramatiq) |
| Huey | Python | Redis | [`adapters/huey`](adapters/huey) |
| arq | Python | Redis | [`adapters/arq`](adapters/arq) |
| Procrastinate | Python | Postgres | [`adapters/procrastinate`](adapters/procrastinate) |
| Sidekiq | Ruby | Redis | [`adapters/sidekiq`](adapters/sidekiq) |
| Resque | Ruby | Redis | [`adapters/resque`](adapters/resque) |
| GoodJob | Ruby | Postgres | [`adapters/good_job`](adapters/good_job) |
| Solid Queue | Ruby | Postgres | [`adapters/solid_queue`](adapters/solid_queue) |
| BullMQ | Node | Redis | [`adapters/bullmq`](adapters/bullmq) |
| pg-boss | Node | Postgres | [`adapters/pg-boss`](adapters/pg-boss) |
| Graphile Worker | Node | Postgres | [`adapters/graphile-worker`](adapters/graphile-worker) |
| Agenda | Node | MongoDB | [`adapters/agenda`](adapters/agenda) |
| Asynq | Go | Redis | [`adapters/hibiken-asynq`](adapters/hibiken-asynq) |
| River | Go | Postgres | [`adapters/river`](adapters/river) |
| Faktory | Go client | Faktory | [`adapters/faktory`](adapters/faktory) |
| Oban | Elixir | Postgres | [`adapters/oban`](adapters/oban) |
| apalis | Rust | Redis, Postgres | [`adapters/apalis`](adapters/apalis) |
| asyncq | Rust | Redis, Postgres | [`adapters/asyncq`](adapters/asyncq) |

Setup per language is in [docs/EXAMPLES.md](docs/EXAMPLES.md#setting-up-the-bundled-adapters).
What each of these does under each fault: **[docs/GUARANTEES.md](docs/GUARANTEES.md)**.

## Use it in CI

```yaml
- uses: biplabku/queue-chaos@v1.0.0
  with:
    adapter: ./chaos/adapter
    broker: redis
    fault: kill
    seeds: 3
```

Full workflow: [examples/workflow.yml](examples/workflow.yml). A matrix over several faults:
[examples/workflow-matrix.yml](examples/workflow-matrix.yml).

## Bugs found so far

| Project | Issue | What | Status |
|---|---|---|---|
| Sidekiq | [#7129](https://github.com/sidekiq/sidekiq/issues/7129) | job lost on shutdown with `-t` under ~3 s | fixed in [#7130](https://github.com/sidekiq/sidekiq/pull/7130) |
| kombu (Celery) | [#2831](https://github.com/celery/kombu/pull/2831) | message lost on Redis partition (A/B data for the fix) | merged |
| Graphile Worker | [#662](https://github.com/graphile/worker/issues/662) | worker exits after a Postgres restart | open |
| Graphile Worker | [#663](https://github.com/graphile/worker/issues/663) | jobs aborted by graceful shutdown stay locked 4 h | open |
| Dramatiq | [#925](https://github.com/Bogdanp/dramatiq/issues/925) | messages stranded in a live worker's ack set after a Redis restart | open |
| Solid Queue | [#842](https://github.com/rails/solid_queue/issues/842) | running jobs released and re-run after a finalize failure (async mode) | open |
| Agenda | [#1824](https://github.com/agenda/agenda/issues/1824) | job runs twice with default `lockLimit`, no faults needed | open |
| apalis-redis | [#127](https://github.com/apalis-dev/apalis-redis/issues/127) | worker exits on a short Redis restart | maintainer asked for a reconnect example + guide ([#128](https://github.com/apalis-dev/apalis-redis/pull/128), [website#30](https://github.com/apalis-dev/website/pull/30)), in review |
| apalis-postgres | [#141](https://github.com/apalis-dev/apalis-postgres/issues/141) (moved from apalis#832) | long task re-run by a second worker while its own worker is still running it (Postgres, defaults) | open |

Every claim has the data behind it in [FINDINGS.md](FINDINGS.md) (dated, retracted results kept visible) and a
repro under [`repros/`](repros). Found a bug with queue-chaos? Open an issue here with the upstream link and I'll add it.

## Full study

`./run_matrix.sh 10 results` runs every queue with the same settings, then `python3 report.py` prints a
per-queue table with 95% confidence intervals. Results are stamped with a checker version and never pooled across versions.

## How to cite

If queue-chaos helped you find a bug or you use it in a paper, please cite it (GitHub's "Cite this repository"
button, or [`CITATION.cff`](CITATION.cff)).

## License

MIT or Apache-2.0, at your option.
