"""One-line config advice for `queue-chaos check`.

Only things measured in this repo are here; every rule names where (FINDINGS.md section or README).
Rules are matched on (preset, fault, anomaly, observed settings). If a case is not measured, there is no rule.
"""

# anomaly names are the ones check uses: lost, dup_unexplained, concurrent, dup_complete
RULES = [
    dict(preset="celery", faults=("kill",), anomaly="lost",
         when=lambda s, b: not s.get("task_acks_late"),
         text="Set task_acks_late=True and task_reject_on_worker_lost=True. With the defaults the message is acked "
              "when the task starts, so a killed worker loses its tasks (FINDINGS 2026-11-25, Celery 5.4.0).",
         source="FINDINGS.md 2026-11-25"),
    dict(preset="celery", faults=("kill",), anomaly="lost",
         when=lambda s, b: bool(s.get("task_acks_late")) and b == "redis",
         text="acks_late is on, so this may be a late redelivery, not a loss: kombu 5.6.2 sweeps unacked messages "
              "about every 100 s whatever visibility_timeout is. Re-run with a longer --drain before concluding.",
         source="FINDINGS.md 2026-11-26 (Celery restore delay)"),
    dict(preset="celery", faults=("term",), anomaly="lost",
         when=lambda s, b: not s.get("task_acks_late"),
         text="Set task_acks_late=True and task_reject_on_worker_lost=True. A graceful shutdown (SIGTERM) that "
              "outlasts its grace period ends in SIGKILL, and with the defaults the tasks still running were already "
              "acked, so they are lost. Measured: Celery 5.6.3 on Redis, 1 s grace, lost 2 of 100 with the defaults, "
              "0 of 100 with both settings (FINDINGS 2026-12-06). Also give workers a shutdown timeout longer than "
              "your longest task.",
         source="FINDINGS.md 2026-12-06 (term with default acks)"),
    dict(preset="celery", faults=("broker-restart",), anomaly="lost",
         when=lambda s, b: b == "redis" and s.get("kombu") == "5.7.0",
         text="kombu 5.7.0: the worker exits when the Redis broker restarts (celery/celery#11054), so queued jobs "
              "are never processed. Fixed by kombu PR #2839 (not in a release yet); pin kombu<5.7.0 until then. "
              "Measured: 3 of 6 broker-restart seeds lost jobs on 5.7.0, 0 of 7 runs with the fix "
              "(experiments/historical/D12b-results.md, row 18).",
         source="D12b-results.md row 18; celery#11054"),
    # rq "lost on kill without Retry -> enqueue with retry=Retry(max=...)" is NOT here: the kill fault did not lose
    # any rq job in this repo's runs (rq's work-horse runs in its own process group and finishes the job), so the
    # claim is not measured. Add it once a run shows it.
]

# Warnings that depend only on the configuration, shown even when no anomaly was found.
CONFIG_RULES = [
    dict(preset="celery",
         when=lambda s, b: (b == "redis" and bool(s.get("task_acks_late"))
                            and isinstance(s.get("visibility_timeout"), (int, float))
                            and s["visibility_timeout"] < 10),
         text="visibility_timeout is under 10 s with acks_late on Redis: a 2 s timeout gave 12-22% duplicate runs "
              "on broker restart, 10 s gave 0.1% (FINDINGS 2026-11-26).",
         source="FINDINGS.md 2026-11-26"),
]


def advise(preset, fault, anomalies, settings, broker):
    """Advice lines for one fault. `anomalies` is the set of anomaly names seen for it."""
    out = []
    for r in RULES:
        if (r["preset"] == preset and fault in r["faults"] and r["anomaly"] in anomalies
                and r["when"](settings, broker)):
            out.append(r["text"])
    return out


def config_warnings(preset, settings, broker):
    return [r["text"] for r in CONFIG_RULES if r["preset"] == preset and r["when"](settings, broker)]
