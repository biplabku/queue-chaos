"""queue-chaos preset: run the harness against the user's own Celery app.

Environment (set by `queue-chaos check`, or by hand):
  QC_APP          module:attr of the Celery app (attr optional: tries `app`, `celery`)
  QC_PRE_IMPORT   comma separated modules imported first (`django` also runs django.setup())
  CHAOS_URL       broker URL; the only setting of the app that is replaced
  CHAOS_CONCURRENCY  worker pool size

Everything else (acks_late, reject_on_worker_lost, prefetch multiplier, visibility_timeout and other
transport options, retry policy) comes from the user's app untouched. Two harness needs are forced:
stdout is not redirected (the protocol lines go there) and broker_connection_retry_on_startup is on.
Per-task options set on the user's own tasks do not apply: the synthetic task only sees the app config.
"""
import json, os, sys, time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from _common import prepare_path, pre_import, load_attr, emit  # noqa: E402

prepare_path()
pre_import()
app = load_attr(os.environ["QC_APP"], ("app", "celery"))
if not hasattr(app, "conf") and hasattr(app, "app"):  # user gave the module, not the app
    app = app.app
app.conf.broker_url = os.environ["CHAOS_URL"]
app.conf.broker_read_url = app.conf.broker_write_url = None
app.conf.worker_redirect_stdouts = False
app.conf.worker_hijack_root_logger = False
app.conf.broker_connection_retry_on_startup = True


@app.task(name="queue_chaos.chaos", ignore_result=True)
def chaos(job_id, work_ms):
    emit("START", job_id)
    time.sleep(work_ms / 1000)
    emit("END", job_id)


def probe():
    c = app.conf
    return dict(
        task_acks_late=bool(c.task_acks_late),
        task_reject_on_worker_lost=bool(c.task_reject_on_worker_lost),
        worker_prefetch_multiplier=c.worker_prefetch_multiplier,
        visibility_timeout=(c.broker_transport_options or {}).get("visibility_timeout"),
        celery=__import__("celery").__version__,
        kombu=__import__("kombu").__version__,
    )


if __name__ == "__main__":
    cmd = sys.argv[1]
    if cmd == "probe":
        print("QC_PROBE " + json.dumps(probe()))
    elif cmd == "enqueue":
        start, end, work_ms = map(int, sys.argv[2:5])
        for i in range(start, end):
            chaos.delay(i, work_ms)
    elif cmd == "work":
        os.environ["CHAOS_WORKER_ID"] = sys.argv[2]
        app.worker_main(["worker", "--loglevel=WARNING", "--pool=prefork",
                         f"--concurrency={os.environ.get('CHAOS_CONCURRENCY', '4')}",
                         "-n", f"{sys.argv[2]}@chaos", "--without-gossip", "--without-mingle"])
    else:
        sys.exit("usage: adapter enqueue <start> <end> <work_ms> | adapter work <worker_id> | adapter probe")
