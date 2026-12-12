import asyncio
import os
import signal
import time

import procrastinate

stuck_s = max(1.0, int(os.environ.get("CHAOS_STUCK_MS", "10000")) / 1000)

app = procrastinate.App(
    connector=procrastinate.PsycopgConnector(conninfo=os.environ["CHAOS_URL"]),
    import_paths=["chaosjob"],
)


def emit(kind, job_id):
    wid = os.environ.get("CHAOS_WORKER_ID", "")
    os.write(1, f"{kind} {job_id} {wid} {int(time.time() * 1000)}\n".encode())


@app.task(
    name="chaos",
    queue="chaos",
    retry=procrastinate.RetryStrategy(max_attempts=25, wait=1),
)
async def chaos(job_id: int, work_ms: int):
    emit("START", job_id)
    _pe = int(os.environ.get("CHAOS_POISON_EVERY") or 0)
    if _pe > 1 and job_id % _pe == _pe - 2:
        if os.environ.get("CHAOS_POISON") == "crash":
            os.kill(os.getpid(), signal.SIGKILL)
        raise RuntimeError("poison job")
    try:
        await asyncio.sleep(work_ms / 1000)
    except asyncio.CancelledError:
        emit("CANCEL", job_id)
        raise
    emit("END", job_id)


@app.periodic(cron="* * * * * *")
@app.task(
    name="retry_stalled_jobs",
    queue="chaos",
    queueing_lock="retry_stalled_jobs",
)
async def retry_stalled_jobs(timestamp: int):
    for job in await app.job_manager.get_stalled_jobs(
        queue="chaos",
        seconds_since_heartbeat=stuck_s,
    ):
        await app.job_manager.retry_job(job)
