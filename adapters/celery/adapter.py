"""queue-chaos adapter for Celery (Redis broker). Protocol: see ../../README.md.

CHAOS_CELERY_MODE:
  default   Celery defaults (task acked when it starts -> documented at-most-once)
  reliable  task_acks_late + task_reject_on_worker_lost (documented at-least-once setup)
CHAOS_STUCK_MS maps to the Redis transport's visibility_timeout (seconds, min 1).
"""
import os, sys, time
from celery import Celery

stuck_s = max(1, int(os.environ.get("CHAOS_STUCK_MS", "2000")) // 1000)
app = Celery("chaos", broker=os.environ["CHAOS_URL"])
app.conf.update(
    task_ignore_result=True,
    worker_redirect_stdouts=False,
    worker_hijack_root_logger=False,
    worker_prefetch_multiplier=1,
    broker_connection_retry_on_startup=True,
    broker_transport_options={"visibility_timeout": stuck_s},
)
if os.environ.get("CHAOS_CELERY_MODE", "default") == "reliable":
    app.conf.update(task_acks_late=True, task_reject_on_worker_lost=True)


def emit(kind, job_id):
    wid = os.environ.get("CHAOS_WORKER_ID", "")
    os.write(1, f"{kind} {job_id} {wid} {int(time.time() * 1000)}\n".encode())


@app.task(name="chaos")
def chaos(job_id, work_ms):
    emit("START", job_id)
    time.sleep(work_ms / 1000)
    emit("END", job_id)


if __name__ == "__main__":
    cmd = sys.argv[1]
    if cmd == "enqueue":
        start, end, work_ms = map(int, sys.argv[2:5])
        for i in range(start, end):
            chaos.delay(i, work_ms)
    elif cmd == "work":
        os.environ["CHAOS_WORKER_ID"] = sys.argv[2]
        app.worker_main(["worker", "--loglevel=WARNING", "--pool=prefork",
                         f"--concurrency={os.environ.get('CHAOS_CONCURRENCY', '4')}",
                         "-n", f"{sys.argv[2]}@%h", "--without-gossip", "--without-mingle"])
    else:
        sys.exit("usage: adapter enqueue <start> <end> <work_ms> | adapter work <worker_id>")
