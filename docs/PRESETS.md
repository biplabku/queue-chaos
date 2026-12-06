# Presets: test your own Celery or rq setup

`queue-chaos check` runs the normal harness against your app without an adapter. It starts a broker container,
runs two workers of your app, injects faults, and checks every job for lost, duplicate and concurrent execution.

    queue-chaos check <celery|rq> [--app module:attr] [--broker redis|rabbitmq] [--faults kill,term,broker-restart]
                      [--seeds 3] [--quick] [--env KEY=VAL ...] [--pre-import MODULE] [--json PATH] [--junit PATH]

The existing `queue-chaos --adapter ...` usage is unchanged.

## Setup

Install queue-chaos into the environment your app runs in (the presets use that Python, so your app's
imports and dependencies work), and run the command from your project root (the current directory is put on
`sys.path`). Docker must be running. For `--broker rabbitmq` your app needs the AMQP client kombu uses
(`amqp`, installed with Celery). Newer kombu also needs `packaging`.

## What a run does

One no-fault baseline (1 seed), then each fault in `--faults` times `--seeds` seeds (`--quick` = 1 seed).
Each run: 100 jobs of 200 ms, 2 workers with 2 processes each, 2 faults inside a 10 s window, then up to
`--drain` seconds for the rest (default 60, rq 90; a run ends as soon as everything finished). Default
total is about 5 minutes for a clean app, longer when jobs get lost and the drain runs out.
Per-run files (events, broker dump, worker stderr) go to `--out` (default `./queue-chaos-results`).

Faults: `kill`, `term`, `pause`, `broker-restart`, `partition` (same meaning as in the main README).
`partition` goes through Toxiproxy and works for both brokers.

## Flags

| flag | meaning |
|---|---|
| `--app module:attr` | Celery: your app (required). rq: optional, see below. Without `:attr`, Celery tries `app` then `celery` |
| `--broker` | `redis` (default) or `rabbitmq` (Celery only) |
| `--faults` | comma list, default `kill,term,broker-restart` |
| `--seeds N` / `--quick` | seeds per fault (default 3) / one seed |
| `--env KEY=VAL` | set an environment variable for your app, repeatable |
| `--pre-import MOD` | import before the app; `django` also runs `django.setup()` |
| `--retry N`, `--job-timeout S` | rq only: `Retry(max=N)` and `job_timeout` on every job |
| `--jobs`, `--drain`, `--out` | jobs per run, max drain seconds, output directory |
| `--json PATH`, `--junit PATH` | machine-readable results |

When `GITHUB_STEP_SUMMARY` is set, a Markdown summary is appended to it.

## Celery preset

Kept from your app: `task_acks_late`, `task_reject_on_worker_lost`, `worker_prefetch_multiplier`,
`broker_transport_options` (visibility_timeout etc.), retry settings, queues and routes, everything else in `app.conf`.

Overridden: `broker_url` (to the harness broker; `broker_read_url`/`broker_write_url` cleared). Forced for the
harness to work: `worker_redirect_stdouts=False`, `worker_hijack_root_logger=False`,
`broker_connection_retry_on_startup=True`, pool `prefork`, concurrency from the harness.

The test job is a synthetic task `queue_chaos.chaos` registered on your app, so it sees your app config but not
options set on your own tasks (`@app.task(acks_late=...)`). Results are not stored (`ignore_result`).
If the visibility_timeout is not set, Redis uses kombu's 1 hour default, so redelivery after a kill will not
happen inside a 5 minute check; set it the way you run in production.

## rq preset

rq has no app object. `--app module:attr` is optional: if it is an `rq.Queue`, its name and `default_timeout`
are used; if it is a `Worker` subclass, that class is the worker. Either way your module is imported.
Default is plain `enqueue()` with no retry, which is what most code does; use `--retry`/`--job-timeout` to match
your setup. Workers run with `job_monitoring_interval = maintenance_interval = 5 s` so abandoned jobs are noticed
within the run. The kill fault hits the worker's process group, but rq's work-horse runs in its own group, so a
killed worker's current job usually still finishes; in the runs here `kill` did not lose rq jobs.

## Reading the result

| column | meaning | fails the check |
|---|---|---|
| lost | job never completed | yes |
| dup_unexplained | ran twice with nothing happening to the first worker or broker | yes |
| concurrent | two live workers ran the same job at once | yes |
| dup_complete | completed more than once (expected under at-least-once) | no |
| redelivered | restarted after its worker was killed | no |

Exit codes: `0` clean, `1` at least one fault has lost, dup_unexplained or concurrent > 0, `2` could not run
(app failed to import, or a run completed nothing, check the worker stderr files under `--out`).
`dup_complete` means your jobs must be idempotent; the check does not judge that.

## Advice lines

Printed only for cases measured in this repo (`qadvice.py` lists each rule and its source in FINDINGS.md). If a failure has no advice, there is no measured rule for it.
