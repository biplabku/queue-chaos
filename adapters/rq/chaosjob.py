"""Job function for the RQ adapter (its own module so the work-horse can import it)."""
import os, time


def emit(kind, job_id):
    os.write(1, f"{kind} {job_id} {os.environ.get('CHAOS_WORKER_ID', '')} {int(time.time() * 1000)}\n".encode())


def chaos(job_id, work_ms):
    emit("START", job_id)
    time.sleep(work_ms / 1000)
    emit("END", job_id)
