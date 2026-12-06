"""queue-chaos preset for RQ. RQ has no app object, so --app is optional.

Environment (set by `queue-chaos check`, or by hand):
  QC_APP            optional module:attr. attr may be an rq Queue (its name and default_timeout are used)
                    or a Worker subclass (used as the worker class). Importing it also loads the user's code.
  QC_PRE_IMPORT     comma separated modules imported first
  QC_RQ_RETRY       Retry(max=N) on every job (default 0 = no retry, which is what plain enqueue() gives)
  QC_RQ_JOB_TIMEOUT job_timeout in seconds (default: the queue's / RQ's default)
  CHAOS_URL         Redis URL

Worker maintenance is sped up (job_monitoring_interval = maintenance_interval = 5 s) so abandoned
jobs are noticed within a short run. SIGTERM works as in rq: warm shutdown, then cold after CHAOS_GRACE_MS.
"""
import os, signal, sys, threading

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from _common import prepare_path, pre_import, load_attr  # noqa: E402
from redis import Redis
from rq import Queue, Retry, Worker

prepare_path()
pre_import()
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from chaosjob import chaos  # noqa: E402

conn = Redis.from_url(os.environ["CHAOS_URL"])
queue_name, default_timeout, worker_cls = "chaos", None, Worker
if os.environ.get("QC_APP"):
    obj = load_attr(os.environ["QC_APP"])
    if isinstance(obj, Queue):
        queue_name, default_timeout = obj.name, obj._default_timeout
    elif isinstance(obj, type) and issubclass(obj, Worker):
        worker_cls = obj
q = Queue(queue_name, connection=conn, default_timeout=default_timeout)


def make_worker(cls):
    class GraceWorker(cls):
        _timer = None

        def request_stop(self, signum, frame):
            if self._timer is None:
                grace = int(os.environ.get("CHAOS_GRACE_MS", "10000")) / 1000
                self._timer = threading.Timer(grace, os.kill, (os.getpid(), signal.SIGTERM))
                self._timer.daemon = True
                self._timer.start()
            return super().request_stop(signum, frame)
    return GraceWorker


if __name__ == "__main__":
    cmd = sys.argv[1]
    retries = int(os.environ.get("QC_RQ_RETRY") or 0)
    timeout = os.environ.get("QC_RQ_JOB_TIMEOUT")
    if cmd == "probe":
        import json, rq
        print("QC_PROBE " + json.dumps(dict(queue=queue_name, retry=retries,
              job_timeout=int(timeout) if timeout else default_timeout, rq=rq.__version__)))
    elif cmd == "enqueue":
        start, end, work_ms = map(int, sys.argv[2:5])
        kw = {}
        if retries:
            kw["retry"] = Retry(max=retries)
        if timeout:
            kw["job_timeout"] = int(timeout)
        with conn.pipeline() as p:
            for i in range(start, end):
                q.enqueue(chaos, i, work_ms, pipeline=p, **kw)
            p.execute()
    elif cmd == "work":
        os.environ["CHAOS_WORKER_ID"] = sys.argv[2]
        make_worker(worker_cls)([q], connection=conn, name=f"chaos-{sys.argv[2]}-{os.getpid()}",
                                job_monitoring_interval=5, maintenance_interval=5).work(logging_level="WARNING")
    else:
        sys.exit("usage: adapter enqueue <start> <end> <work_ms> | adapter work <worker_id> | adapter probe")
