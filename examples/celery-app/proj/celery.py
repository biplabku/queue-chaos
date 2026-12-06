"""Tiny Celery app for trying `queue-chaos check`. Run the commands from examples/celery-app.

    queue-chaos check celery --app proj.celery:app --quick        # bad: acks_late off
    queue-chaos check celery --app proj.good:app --quick          # good: acks_late + reject_on_worker_lost

The broker URL here is a placeholder; queue-chaos replaces it with its own broker.
"""
from celery import Celery

app = Celery("example", broker="redis://localhost:6379/0")
app.conf.update(
    task_acks_late=False,               # Celery's default: the message is acked when the task starts
    task_reject_on_worker_lost=False,
    worker_prefetch_multiplier=1,
    broker_transport_options={"visibility_timeout": 10},
)


@app.task
def add(x, y):
    return x + y
