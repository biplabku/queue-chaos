# CHAOS_POISON_EVERY/CHAOS_POISON: poison-job test (crash kills the executing process; raise throws) (procrastinate: the worker process dies)
"""queue-chaos adapter for Procrastinate 3.12.0 (Postgres). Protocol: see ../../README.md.

CHAOS_STUCK_MS -> stalled_worker_timeout (seconds, min 1; update_heartbeat_interval = stalled_worker_timeout / 3)
  and seconds_since_heartbeat for periodic stalled-job recovery: a @app.periodic task runs every second
  (`cron="* * * * * *"`, `queueing_lock="retry_stalled_jobs"`) and calls
  `app.job_manager.get_stalled_jobs(queue="chaos", seconds_since_heartbeat=stuck_s)` + `retry_job(job)`
  to re-enqueue `doing` jobs left behind by killed workers.
CHAOS_GRACE_MS -> shutdown_graceful_timeout (seconds; jobs still running past the deadline have their asyncio
  task cancelled, print CANCEL, and are aborted/retried by Procrastinate).
Non-default settings:
  queue='chaos', concurrency=CHAOS_CONCURRENCY, fetch_job_polling_interval=0.5,
  retry=RetryStrategy(max_attempts=25, wait=1) so aborted/failed runs drain promptly.
"""
import asyncio
import logging
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from chaosjob import app, chaos, stuck_s

grace_s = int(os.environ.get("CHAOS_GRACE_MS", "3000")) / 1000


async def ensure_schema():
    for attempt in range(20):
        try:
            await app.schema_manager.apply_schema_async()
            return
        except Exception as exc:
            msg = f"{exc} {exc.__cause__ or ''}".lower()
            if "already exists" in msg:
                return
            if attempt == 19:
                raise
            await asyncio.sleep(0.1 + attempt * 0.05)


async def enqueue(start: int, end: int, work_ms: int):
    async with app.open_async():
        await ensure_schema()
        for i in range(start, end):
            await chaos.defer_async(job_id=i, work_ms=work_ms)


async def work(wid: str):
    os.environ["CHAOS_WORKER_ID"] = wid
    logging.basicConfig(level=logging.WARNING, stream=sys.stderr)
    async with app.open_async():
        await ensure_schema()
        await app.run_worker_async(
            queues=["chaos"],
            name=wid,
            concurrency=int(os.environ.get("CHAOS_CONCURRENCY", "4")),
            fetch_job_polling_interval=0.5,
            shutdown_graceful_timeout=grace_s,
            update_heartbeat_interval=max(0.5, stuck_s / 3),
            stalled_worker_timeout=stuck_s,
        )


if __name__ == "__main__":
    if len(sys.argv) >= 5 and sys.argv[1] == "enqueue":
        asyncio.run(enqueue(*map(int, sys.argv[2:5])))
    elif len(sys.argv) >= 3 and sys.argv[1] == "work":
        asyncio.run(work(sys.argv[2]))
    else:
        sys.exit("usage: adapter enqueue <start> <end> <work_ms> | adapter work <worker_id>")
