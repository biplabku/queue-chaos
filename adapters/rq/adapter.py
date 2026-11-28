"""queue-chaos adapter for RQ (Redis). Protocol: see ../../README.md.

RQ treats a started job as abandoned once its heartbeat TTL (job_monitoring_interval + 60 s, fixed margin)
expires and a worker's maintenance pass runs; CHAOS_STUCK_MS has no equivalent and is ignored. Set here:
job_monitoring_interval = maintenance_interval = 5 s, Retry(max=25) so abandoned jobs are retried
(by default RQ moves them to the FailedJobRegistry). SIGTERM: RQ warm shutdown (finish the current job);
if it is still running after CHAOS_GRACE_MS, a second SIGTERM = RQ's cold shutdown (horse killed).
CHAOS_RQ_QUEUES=2: the worker also listens on an empty second queue, as a multi-queue worker does; RQ then
dequeues with BLPOP over both keys instead of LMOVE into its intermediate queue (rq/rq#1716, #2079).
"""
import os, signal, sys, threading
from redis import Redis
from rq import Queue, Retry, Worker

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from chaosjob import chaos  # noqa: E402

conn = Redis.from_url(os.environ["CHAOS_URL"])
q = Queue("chaos", connection=conn)


class GraceWorker(Worker):
    _timer = None

    def request_stop(self, signum, frame):
        if self._timer is None:
            grace = int(os.environ.get("CHAOS_GRACE_MS", "10000")) / 1000
            self._timer = threading.Timer(grace, os.kill, (os.getpid(), signal.SIGTERM))
            self._timer.daemon = True
            self._timer.start()
        return super().request_stop(signum, frame)


if __name__ == "__main__":
    cmd = sys.argv[1]
    if cmd == "enqueue":
        start, end, work_ms = map(int, sys.argv[2:5])
        with conn.pipeline() as p:
            for i in range(start, end):
                q.enqueue(chaos, i, work_ms, retry=Retry(max=25), pipeline=p)
            p.execute()
    elif cmd == "work":
        os.environ["CHAOS_WORKER_ID"] = sys.argv[2]
        queues = [q] if os.environ.get("CHAOS_RQ_QUEUES", "1") == "1" else [q, Queue("chaos-other", connection=conn)]
        GraceWorker(queues, connection=conn, name=f"chaos-{sys.argv[2]}-{os.getpid()}",
                    job_monitoring_interval=5, maintenance_interval=5).work(logging_level="WARNING")
    else:
        sys.exit("usage: adapter enqueue <start> <end> <work_ms> | adapter work <worker_id>")
