# CHAOS_POISON_EVERY/CHAOS_POISON: poison-job test (crash kills the executing process; raise throws) (rq: the forked work-horse child dies, not the worker)
"""Job function for the RQ adapter (its own module so the work-horse can import it)."""
import os, time


def emit(kind, job_id):
    os.write(1, f"{kind} {job_id} {os.environ.get('CHAOS_WORKER_ID', '')} {int(time.time() * 1000)}\n".encode())


def chaos(job_id, work_ms):
    emit("START", job_id)
    _pe = int(os.environ.get("CHAOS_POISON_EVERY") or 0)
    if _pe > 1 and job_id % _pe == _pe - 2:
        if os.environ.get("CHAOS_POISON") == "crash":
            __import__("os").kill(os.getpid(), __import__("signal").SIGKILL)
        raise RuntimeError("poison job")
    time.sleep(work_ms / 1000)
    emit("END", job_id)
