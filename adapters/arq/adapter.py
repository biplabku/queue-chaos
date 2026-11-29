# CHAOS_POISON_EVERY/CHAOS_POISON: poison-job test (crash kills the executing process; raise throws) (arq: the worker process dies)
"""queue-chaos adapter for arq 0.28.0 (Redis). Protocol: see ../../README.md.
CHAOS_JOB=cpu: busy-loop instead of sleep (slow-consumer test); CHAOS_JOB=block: time.sleep in the async handler.

CHAOS_STUCK_MS -> job_timeout (seconds, min 1). arq has no lease refresh: when a worker picks a job it sets
  `arq:in-progress:<id>` for job_timeout + 10 s (arq default margin, left unchanged), and other workers skip the job while
  that key exists. So a dead worker's job becomes runnable again after job_timeout + 10 s, and a job is cancelled when it
  runs past job_timeout (arq's own guard against a second concurrent run).
Non-default settings:
  max_jobs=CHAOS_CONCURRENCY, queue_name='chaos', max_tries=25 (default 5), job_timeout from CHAOS_STUCK_MS (above), keep_result=0 (no result keys kept),
    allow_abort_jobs=False (default), retry_jobs=True (default).
  Retries: the job body never raises, so Retry(defer=1) is never used. A SIGKILLed worker leaves the job in the queue
    zset with an in-progress key; after it expires another worker runs it again (job_try is only bumped by
    enqueue_job_try/retry key, so a killed run does not consume max_tries in practice). A job cancelled at the
    SIGTERM deadline (asyncio.CancelledError, retry_jobs=True) is logged "cancelled, will be run again": the
    in-progress key is deleted and the job stays in the zset, so it is runnable immediately by any worker.
  Worker runs in-process (Worker.run()), not via the `arq` CLI, so SIGKILL of the adapter pid leaves no orphans.
SIGTERM/SIGINT: arq's own handler with job_completion_wait=CHAOS_GRACE_MS/1000 (handle_sig_wait_for_completion):
  stops picking jobs, waits up to that long for running jobs, then cancels the remainder and closes. Cancelled jobs
  print CANCEL (only while the body is running) and the CancelledError is re-raised so arq requeues them.
"""
import asyncio, os, sys, time
from arq import create_pool, func
from arq.connections import RedisSettings


def emit(kind, job_id):
    wid = os.environ.get("CHAOS_WORKER_ID", "")
    os.write(1, f"{kind} {job_id} {wid} {int(time.time() * 1000)}\n".encode())


async def chaos(ctx, job_id, work_ms):
    emit("START", job_id)
    _pe = int(os.environ.get("CHAOS_POISON_EVERY") or 0)
    if _pe > 1 and job_id % _pe == _pe - 2:
        if os.environ.get("CHAOS_POISON") == "crash":
            __import__("os").kill(os.getpid(), __import__("signal").SIGKILL)
        raise RuntimeError("poison job")
    try:
        _m = os.environ.get("CHAOS_JOB")
        if _m == "cpu":
            _t = time.monotonic(); _x = 0
            while time.monotonic() - _t < work_ms / 1000:
                _x = (_x * 31 + 7) % 1000003
        elif _m == "block":
            time.sleep(work_ms / 1000)
        else:
            await asyncio.sleep(work_ms / 1000)
    except asyncio.CancelledError:
        emit("CANCEL", job_id)
        raise
    emit("END", job_id)


def settings():
    return RedisSettings.from_dsn(os.environ["CHAOS_URL"])


async def enqueue(start, end, work_ms):
    pool = await create_pool(settings(), default_queue_name="chaos")
    for i in range(start, end):
        await pool.enqueue_job("chaos", i, work_ms)
    await pool.aclose()


def work(wid):
    import logging
    from arq.worker import Worker
    os.environ["CHAOS_WORKER_ID"] = wid
    logging.basicConfig(level=logging.WARNING, stream=sys.stderr)
    w = Worker(functions=[func(chaos, name="chaos")], redis_settings=settings(), queue_name="chaos",
               max_jobs=int(os.environ.get("CHAOS_CONCURRENCY", "4")), max_tries=25, job_timeout=max(1, int(os.environ.get("CHAOS_STUCK_MS", "10000")) // 1000),
               keep_result=0, health_check_interval=3600,
               job_completion_wait=int(os.environ.get("CHAOS_GRACE_MS", "3000")) / 1000)
    w.run()
    os._exit(0)


if __name__ == "__main__":
    if len(sys.argv) >= 5 and sys.argv[1] == "enqueue":
        asyncio.run(enqueue(*map(int, sys.argv[2:5])))
    elif len(sys.argv) >= 3 and sys.argv[1] == "work":
        work(sys.argv[2])
    else:
        sys.exit("usage: adapter enqueue <start> <end> <work_ms> | adapter work <worker_id>")
