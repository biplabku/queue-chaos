# Brief for writing a queue-chaos adapter (read fully, keep token use low)

Repo root: this repository. Your adapter goes in `adapters/<name>/`.
Read ONE reference adapter only: `adapters/celery/adapter.py` (Python), `adapters/sidekiq/` (Ruby), `adapters/good_job/`
(Ruby+Rails+Postgres), `adapters/pg-boss/adapter.mjs` (Node+Postgres). Do not read chaos.py or results.

## Protocol (README.md)
Executable `adapters/<name>/adapter` (sh wrapper: `DIR="$(cd "$(dirname "$0")" && pwd)"`, then `cd "$DIR" && exec ...`).
Env: CHAOS_URL (redis://127.0.0.1:PORT/0 or postgres://postgres:chaos@127.0.0.1:PORT/chaos), CHAOS_CONCURRENCY,
CHAOS_STUCK_MS (lease/visibility/stuck timeout if the queue has one; else ignore and say so), CHAOS_GRACE_MS (graceful
shutdown budget), CHAOS_WORKER_ID is argv for `work`.
- `adapter enqueue <start> <end> <work_ms>`: enqueue jobs ids start..end-1 (job args: id, work_ms), then exit.
- `adapter work <worker_id>`: run until signalled. Job body: print `START <id> <worker_id> <unix_ms>`, sleep work_ms,
  print `END <id> <worker_id> <unix_ms>`. If the queue cancels a running job (shutdown deadline), print `CANCEL ...`
  ONLY while the job is running (never after END). Lines must be written unbuffered/synchronously to fd 1
  (a SIGKILL right after END must not lose the line). Nothing else on stdout; logs to stderr at warning level.
- SIGTERM: use the queue's OWN graceful shutdown with CHAOS_GRACE_MS as its timeout. Must actually wait for running jobs.
- Retries: if the queue retries failed/interrupted jobs, set retry delay ~1 s and ~25 attempts so runs drain.
- Schema/migrations: create them from both `enqueue` and `work` (workers may start first), retry on races.
- Use queue name `chaos`. Pin exact versions (latest stable) in a lockfile; deps dirs (.venv, vendor, node_modules,
  _build) must be gitignored (check ../../.gitignore; add a line if missing).
- Top-of-file comment: what CHAOS_STUCK_MS maps to, every non-default setting and why, SIGTERM behaviour.
Toolchains: Python 3.12 at /opt/homebrew/bin/python3.12 (make `.venv`), Ruby 4.0.10 at /opt/homebrew/opt/ruby/bin
(BUNDLE_PATH=vendor/bundle), Node 22, Go 1.25. Docker is running.

## Lessons from previous adapters (each was a real bug)
1. The library must actually load what you think (check versions/paths).
2. Stdout writer must outlive individual job processes/threads.
3. The queue must be started so its own shutdown runs (e.g. under its supervisor), or SIGTERM kills it instantly.
4. A worker's cwd may differ from the adapter dir: the wrapper must `cd "$DIR"`.
5. Many concurrent `work` processes must not block each other (build locks etc.).

## Standalone check (do NOT run chaos.py — the harness is busy and shares ports)
Start your own container on YOUR assigned port only, e.g. `docker run -d --name qc-<name> -p <PORT>:6379 redis:7`
or `docker run -d --name qc-<name> -e POSTGRES_PASSWORD=chaos -e POSTGRES_DB=chaos -p <PORT>:5432 postgres:16`.
Then: enqueue 20 jobs (work_ms 200); start 2 workers in background (CHAOS_CONCURRENCY=2, CHAOS_GRACE_MS=3000);
wait until 20 END lines; check every id 0..19 has exactly one START and one END; then enqueue 8 jobs with work_ms 4000,
wait 1 s, SIGTERM one worker and time how long it takes to exit (must respect the grace budget: jobs finish or are
cancelled at ~3 s, then requeued/retried by the queue). Also SIGKILL test: enqueue 6 jobs of 3000 ms, SIGKILL a worker
mid-job, start a new worker, report whether/when the killed jobs ran again. Remove your container at the end.
Kill any worker processes you started. Do not touch other containers (queue-chaos-*, sk-*, gj-*).

## Report back (short, <= 25 lines)
Versions pinned; what CHAOS_STUCK_MS maps to; non-default settings; standalone results (20/20 once? TERM exit time and
what happened to running jobs; SIGKILL recovery time); anything surprising (possible queue bug — describe, don't claim).
No git commits.
