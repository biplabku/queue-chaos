# CHAOS_POISON_EVERY/CHAOS_POISON: poison-job test (crash kills the executing process; raise throws) (dramatiq: the worker process dies)
"""queue-chaos adapter for Dramatiq (RedisBroker). Protocol: see ../../README.md.

CHAOS_STUCK_MS -> RedisBroker(heartbeat_timeout=<ms>). Dramatiq has no per-message visibility timeout:
  each worker's broker_id heartbeat is refreshed by every broker command; when a broker's heartbeat is older
  than heartbeat_timeout, the Lua maintenance step requeues that broker's unacked messages. (dead_message_ttl
  only governs how long dead-lettered messages are kept, so it is left default.)
Non-default settings:
  maintenance_chance=1_000_000  default 1000/1e6 runs maintenance on ~0.1% of commands, so a dead worker's
    messages would be requeued late/unpredictably; 1e6 = every command, making heartbeat_timeout the real bound.
  Retries(max_retries=25, min_backoff=1000, max_backoff=1000): ~1 s retry delay, 25 attempts (default 20, 15 s+).
  Worker: one process running dramatiq.Worker(worker_threads=CHAOS_CONCURRENCY) in-process (same as the CLI's
  --processes 1 --threads N, but without the CLI supervisor: the supervisor forks a child that survives a SIGKILL
  of the adapter pid and keeps running jobs as an orphan, which would corrupt the kill test).
SIGTERM: handler calls Worker.stop(timeout=CHAOS_GRACE_MS) (what the CLI does; its default is 10 min):
  consumers stop, running jobs get up to the grace budget, unstarted prefetched messages are requeued.
  Jobs still running at the deadline are not cancelled (threads cannot be killed); no CANCEL lines are printed.
"""
import os, sys, time
import dramatiq
from dramatiq.brokers.redis import RedisBroker
from dramatiq.middleware import default_middleware, Retries

stuck_ms = int(os.environ.get("CHAOS_STUCK_MS", "2000"))
mw = [m() for m in default_middleware if m is not Retries]
mw.append(Retries(max_retries=25, min_backoff=1000, max_backoff=1000))
# Prometheus middleware is not in the defaults in v2, so no metrics HTTP server is started.
broker = RedisBroker(url=os.environ["CHAOS_URL"], middleware=mw,
                     heartbeat_timeout=max(1, stuck_ms), maintenance_chance=1_000_000)
dramatiq.set_broker(broker)


def emit(kind, job_id):
    wid = os.environ.get("CHAOS_WORKER_ID", "")
    os.write(1, f"{kind} {job_id} {wid} {int(time.time() * 1000)}\n".encode())


@dramatiq.actor(queue_name="chaos", actor_name="chaos", max_retries=25, min_backoff=1000, max_backoff=1000)
def chaos(job_id, work_ms):
    emit("START", job_id)
    _pe = int(os.environ.get("CHAOS_POISON_EVERY") or 0)
    if _pe > 1 and job_id % _pe == _pe - 2:
        if os.environ.get("CHAOS_POISON") == "crash":
            __import__("os").kill(os.getpid(), __import__("signal").SIGKILL)
        raise RuntimeError("poison job")
    time.sleep(work_ms / 1000)
    emit("END", job_id)


if __name__ == "__main__":
    if len(sys.argv) >= 5 and sys.argv[1] == "enqueue":
        start, end, work_ms = map(int, sys.argv[2:5])
        for i in range(start, end):
            chaos.send(i, work_ms)
    elif len(sys.argv) >= 3 and sys.argv[1] == "work":
        import signal, threading
        os.environ["CHAOS_WORKER_ID"] = sys.argv[2]
        worker = dramatiq.Worker(broker, worker_threads=int(os.environ.get("CHAOS_CONCURRENCY", "4")),
                                 queues={"chaos"})
        worker.start()
        done = threading.Event()
        signal.signal(signal.SIGINT, signal.SIG_IGN)
        signal.signal(signal.SIGTERM, lambda *_: done.set())
        done.wait()
        worker.stop(timeout=int(os.environ.get("CHAOS_GRACE_MS", "3000")))
        broker.close()
        os._exit(0)
    else:
        sys.exit("usage: adapter enqueue <start> <end> <work_ms> | adapter work <worker_id>")
