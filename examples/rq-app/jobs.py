"""Tiny rq setup for trying `queue-chaos check rq`. Run the commands from examples/rq-app.

    queue-chaos check rq --app jobs:queue --quick                # no retry: jobs of a killed worker are lost
    queue-chaos check rq --app jobs:queue --retry 3 --quick      # same with Retry(max=3)

The Redis connection here is a placeholder; queue-chaos uses its own broker.
"""
from redis import Redis
from rq import Queue

queue = Queue("example", connection=Redis())
