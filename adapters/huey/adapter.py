# CHAOS_POISON_EVERY/CHAOS_POISON: poison-job test (crash kills the executing process; raise throws) (huey: the consumer process dies)
"""queue-chaos adapter for Huey 3.x (RedisHuey). Protocol: see ../../README.md.

CHAOS_STUCK_MS: ignored. Huey has no visibility timeout/lease/ack: a task is popped (removed) from the
  Redis list before it runs, so nothing is ever re-delivered because it looks stuck.
Non-default settings:
  - Consumer(worker_type='thread', workers=CHAOS_CONCURRENCY): as specified.
  - graceful_signal='TERM': by default Huey treats SIGINT as graceful and SIGTERM as immediate
    (interrupt). The harness sends SIGTERM, so we swap the mapping to use Huey's own graceful shutdown.
  - shutdown_timeout=CHAOS_GRACE_MS/1000: Huey supports this; after it elapses the consumer calls
    _interrupt_workers (thread workers cannot be interrupted), emits SIGNAL_INTERRUPTED for tasks still
    in flight, and the process exits, abandoning them (daemon threads). We print CANCEL for those.
    Huey does NOT re-queue them (no at-least-once on shutdown timeout).
  - Tasks: retries=25, retry_delay=1 (only applies to tasks that raise; a SIGKILLed/cancelled task is
    not retried because the exception path never runs).
  - initial_delay/max_delay lowered so idle polling is responsive; results disabled.
"""
import logging, os, sys, time
from huey import RedisHuey, signals

huey = RedisHuey("chaos", url=os.environ["CHAOS_URL"], results=False, store_none=False)
WID = ""


def emit(kind, job_id):
    os.write(1, f"{kind} {job_id} {WID} {int(time.time() * 1000)}\n".encode())


@huey.task(retries=25, retry_delay=1, name="chaos")
def chaos(job_id, work_ms):
    emit("START", job_id)
    _pe = int(os.environ.get("CHAOS_POISON_EVERY") or 0)
    if _pe > 1 and job_id % _pe == _pe - 2:
        if os.environ.get("CHAOS_POISON") == "crash":
            __import__("os").kill(os.getpid(), __import__("signal").SIGKILL)
        raise RuntimeError("poison job")
    time.sleep(work_ms / 1000)
    emit("END", job_id)


@huey.signal(signals.SIGNAL_INTERRUPTED)
def on_interrupted(signal, task, *a, **kw):
    # Fired in the main thread after shutdown_timeout while the task thread is still running.
    emit("CANCEL", task.args[0])


if __name__ == "__main__":
    logging.basicConfig(level=logging.WARNING, stream=sys.stderr)
    cmd = sys.argv[1]
    if cmd == "enqueue":
        start, end, work_ms = map(int, sys.argv[2:5])
        for i in range(start, end):
            chaos(i, work_ms)
    elif cmd == "work":
        WID = sys.argv[2]
        from huey.consumer import Consumer
        grace = int(os.environ.get("CHAOS_GRACE_MS", "5000")) / 1000
        Consumer(huey, workers=int(os.environ.get("CHAOS_CONCURRENCY", "4")), worker_type="thread",
                 graceful_signal="TERM", shutdown_timeout=grace,
                 initial_delay=0.05, max_delay=0.5, periodic=False).run()
    else:
        sys.exit("usage: adapter enqueue <start> <end> <work_ms> | adapter work <worker_id>")
