"""`queue-chaos check`: run the harness against your own Celery / rq setup and print a verdict per fault.

Each run is a normal chaos.py run (one subprocess per run), so results are the same kind the study uses; only
the defaults are shorter. See docs/PRESETS.md.

Exit codes: 0 clean, 1 confident anomaly (lost / dup_unexplained / concurrent > 0), 2 could not run
(bad arguments, app does not import, or a run completed nothing).
"""
import argparse, glob, json, os, subprocess, sys, time
from xml.sax.saxutils import escape, quoteattr

import qadvice

HERE = os.path.dirname(os.path.abspath(__file__))
FAULTS_OK = ("kill", "term", "pause", "broker-restart", "partition")
ANOMALIES = ("lost", "dup_unexplained", "concurrent")   # these fail the check
PRESET_BROKERS = {"celery": ("redis", "rabbitmq"), "rq": ("redis",)}


def parse_args(argv):
    ap = argparse.ArgumentParser(prog="queue-chaos check", description=__doc__.split("\n\n")[0])
    ap.add_argument("preset", choices=sorted(PRESET_BROKERS))
    ap.add_argument("--app", help="module:attr of your Celery app (rq: optional Queue or Worker subclass)")
    ap.add_argument("--broker", choices=["redis", "rabbitmq"], default="redis")
    ap.add_argument("--faults", default="kill,term,broker-restart",
                    help="comma list from: " + ",".join(FAULTS_OK))
    ap.add_argument("--seeds", type=int, default=3)
    ap.add_argument("--quick", action="store_true", help="one seed per fault")
    ap.add_argument("--env", action="append", default=[], metavar="KEY=VAL",
                    help="environment variable for your app (repeatable), e.g. DJANGO_SETTINGS_MODULE=proj.settings")
    ap.add_argument("--pre-import", default="", metavar="MODULE", help="import before the app (comma list); "
                    "'django' also runs django.setup()")
    ap.add_argument("--json", metavar="PATH")
    ap.add_argument("--junit", metavar="PATH")
    ap.add_argument("--retry", type=int, default=0, help="rq only: Retry(max=N) on every job")
    ap.add_argument("--job-timeout", type=int, default=0, help="rq only: job_timeout in seconds")
    ap.add_argument("--jobs", type=int, default=100)
    ap.add_argument("--drain", type=float, default=None, help="max seconds to wait for jobs after the faults "
                    "(default 60, rq 90)")
    ap.add_argument("--out", default="queue-chaos-results", help="directory for per-run files and worker stderr")
    a = ap.parse_args(argv)
    a.faults = [f for f in a.faults.split(",") if f]
    bad = [f for f in a.faults if f not in FAULTS_OK]
    if bad:
        ap.error(f"unknown fault(s) {bad}; choose from {list(FAULTS_OK)}")
    if a.broker not in PRESET_BROKERS[a.preset]:
        ap.error(f"preset {a.preset} supports --broker {'/'.join(PRESET_BROKERS[a.preset])}")
    if a.preset == "celery" and not a.app:
        ap.error("the celery preset needs --app module:attr")
    if a.preset != "rq" and (a.retry or a.job_timeout):
        ap.error("--retry and --job-timeout are rq flags")
    for kv in a.env:
        if "=" not in kv:
            ap.error(f"--env expects KEY=VAL, got {kv!r}")
    if a.quick:
        a.seeds = 1
    if a.seeds < 1:
        ap.error("--seeds must be at least 1")
    if a.drain is None:
        # Celery on Redis with acks_late: kombu restores unacked messages on a ~100 s sweep, so a shorter drain
        # reports late redeliveries as lost (FINDINGS 2026-11-26; seen again in the 2026-12-06 smoke runs).
        a.drain = 90.0 if a.preset == "rq" else 150.0 if (a.preset == "celery" and a.broker == "redis") else 60.0
    return a


def run_env(a):
    env = dict(os.environ, QC_PYTHON=sys.executable)
    if a.app:
        env["QC_APP"] = a.app
    if a.pre_import:
        env["QC_PRE_IMPORT"] = a.pre_import
    if a.retry:
        env["QC_RQ_RETRY"] = str(a.retry)
    if a.job_timeout:
        env["QC_RQ_JOB_TIMEOUT"] = str(a.job_timeout)
    for kv in a.env:
        k, _, v = kv.partition("=")
        env[k] = v
    return env


def adapter_path(preset):
    path = os.path.join(HERE, "queue_chaos_presets", preset, "adapter")
    if not os.access(path, os.X_OK):  # wheels/sdists can drop the exec bit on package data
        try:
            os.chmod(path, 0o755)
        except OSError:
            import tempfile
            d = tempfile.mkdtemp(prefix="qc-preset-")
            w = os.path.join(d, "adapter")
            with open(w, "w") as f:
                f.write('#!/bin/sh\n[ "$(uname)" = Darwin ] && export FORKED_BY_MULTIPROCESSING=1\n'
                        'exec "${QC_PYTHON:-python3}" "%s" "$@"\n' % os.path.join(os.path.dirname(path), "adapter.py"))
            os.chmod(w, 0o755)
            path = w
    return path


def probe(a, env):
    """Import the user's app once, in the adapter's own process, and read back the settings that matter."""
    url = {"redis": "redis://127.0.0.1:1", "rabbitmq": "amqp://guest:guest@127.0.0.1:1//"}[a.broker]
    p = subprocess.run([adapter_path(a.preset), "probe"], env=dict(env, CHAOS_URL=url),
                       capture_output=True, text=True)
    for line in p.stdout.splitlines():
        if line.startswith("QC_PROBE "):
            return json.loads(line[len("QC_PROBE "):])
    sys.stderr.write(p.stderr[-2000:] + "\n")
    raise SystemExit(f"could not load your app ({a.app}); fix the error above (rc={p.returncode})")


def one_run(a, env, fault, seed):
    out = os.path.join(a.out, f"{fault}-seed{seed}")
    cmd = [sys.executable, os.path.join(HERE, "chaos.py"), "--adapter", adapter_path(a.preset),
           "--backend", a.broker, "--fault", fault, "--seed", str(seed), "--out", out,
           "--jobs", str(a.jobs), "--work-ms", "200", "--workers", "2", "--concurrency", "2",
           "--drain", str(a.drain), "--fault-window", "10"]
    if fault != "none":
        cmd += ["--faults", "2"]
    t0 = time.time()
    p = subprocess.run(cmd, env=env, capture_output=True, text=True)
    row = dict(fault=fault, seed=seed, rc=p.returncode, secs=round(time.time() - t0), out=out)
    files = sorted(glob.glob(os.path.join(out, "*.json")))
    if p.returncode == 2 or not files:
        row.update(valid=False, note=(p.stdout.strip().splitlines() or p.stderr.strip().splitlines() or [""])[-1])
        return row
    res = json.load(open(files[-1]))["result"]
    row.update(valid=True, completed=res["completed_once"], faults_injected=json.load(open(files[-1]))["faults_injected"],
               **{k: len(res[k]) for k in ("lost", "dup_complete", "dup_unexplained", "concurrent", "redelivered")})
    return row


def summarize(a, settings, rows):
    """Per-fault verdicts from the raw run rows."""
    verdicts = []
    for fault in ["none"] + a.faults:
        rs = [r for r in rows if r["fault"] == fault]
        if not rs:
            continue
        v = dict(fault=fault, seeds=len(rs), runs=rs)
        if any(not r["valid"] for r in rs):
            v.update(status="INVALID", anomalies=[], **{k: None for k in
                     ("lost", "dup_complete", "dup_unexplained", "concurrent", "redelivered")})
        else:
            for k in ("lost", "dup_complete", "dup_unexplained", "concurrent", "redelivered"):
                v[k] = sum(r[k] for r in rs)
            v["anomalies"] = [k for k in ANOMALIES if v[k] > 0]
            v["status"] = "ANOMALY" if v["anomalies"] else "ok"
        v["advice"] = qadvice.advise(a.preset, fault, set(v["anomalies"]), settings, a.broker)
        verdicts.append(v)
    return verdicts


def exit_code(verdicts):
    if any(v["anomalies"] for v in verdicts):
        return 1
    if any(v["status"] == "INVALID" for v in verdicts):
        return 2
    return 0


def render_table(verdicts):
    cols = ["fault", "seeds", "status", "lost", "dup_unexpl", "concurrent", "dup_complete", "redelivered"]
    rows = [[v["fault"], v["seeds"], v["status"], v["lost"], v["dup_unexplained"], v["concurrent"],
             v["dup_complete"], v["redelivered"]] for v in verdicts]
    rows = [["-" if c is None else str(c) for c in r] for r in rows]
    w = [max(len(c), *(len(r[i]) for r in rows)) for i, c in enumerate(cols)]
    line = lambda r: "  ".join(x.ljust(w[i]) for i, x in enumerate(r))
    return "\n".join([line(cols), line(["-" * n for n in w])] + [line(r) for r in rows])


def render_markdown(a, settings, verdicts, warnings, code):
    md = [f"## queue-chaos check: {a.preset} on {a.broker}", "",
          f"Result: **{'FAIL' if code == 1 else 'could not run' if code == 2 else 'pass'}**. "
          "Failing columns are lost, dup_unexplained and concurrent; dup_complete and redelivered are expected "
          "under at-least-once and only reported.", "",
          "| fault | seeds | status | lost | dup_unexplained | concurrent | dup_complete | redelivered |",
          "|---|---|---|---|---|---|---|---|"]
    for v in verdicts:
        md.append("| " + " | ".join("-" if x is None else str(x) for x in (
            v["fault"], v["seeds"], v["status"], v["lost"], v["dup_unexplained"], v["concurrent"],
            v["dup_complete"], v["redelivered"])) + " |")
    md += ["", "Settings read from your app: `" + json.dumps(settings, sort_keys=True) + "`"]
    notes = [(v["fault"], t) for v in verdicts for t in v["advice"]]
    if notes or warnings:
        md += ["", "### Advice"]
        md += [f"- {w}" for w in warnings] + [f"- **{f}**: {t}" for f, t in notes]
    return "\n".join(md) + "\n"


def render_junit(a, verdicts, secs):
    fails = sum(1 for v in verdicts if v["anomalies"])
    errs = sum(1 for v in verdicts if v["status"] == "INVALID")
    x = ['<?xml version="1.0" encoding="UTF-8"?>',
         f'<testsuite name={quoteattr(f"queue-chaos {a.preset} {a.broker}")} tests="{len(verdicts)}" '
         f'failures="{fails}" errors="{errs}" time="{secs}">']
    for v in verdicts:
        t = sum(r["secs"] for r in v["runs"])
        x.append(f'  <testcase classname={quoteattr("queue-chaos." + a.preset)} name={quoteattr(v["fault"])} time="{t}">')
        if v["status"] == "INVALID":
            notes = "; ".join(r.get("note", "") for r in v["runs"] if not r["valid"])
            x.append(f'    <error message={quoteattr("run completed nothing: " + notes)}/>')
        elif v["anomalies"]:
            msg = ", ".join(f"{k}={v[k]}" for k in v["anomalies"])
            body = "\n".join(v["advice"])
            x.append(f'    <failure message={quoteattr(msg)}>{escape(body)}</failure>')
        x.append("  </testcase>")
    x.append("</testsuite>")
    return "\n".join(x) + "\n"


def main(argv):
    a = parse_args(argv)
    env = run_env(a)
    settings = probe(a, env)
    print(f"queue-chaos check: {a.preset} on {a.broker}; settings: {json.dumps(settings, sort_keys=True)}")
    t0 = time.time()
    rows = []
    plan = [("none", 1)] + [(f, s) for f in a.faults for s in range(1, a.seeds + 1)]
    for i, (fault, seed) in enumerate(plan, 1):
        r = one_run(a, env, fault, seed)
        rows.append(r)
        if r["valid"]:
            print(f"[{i}/{len(plan)}] {fault} seed {seed}: completed={r['completed']} lost={r['lost']} "
                  f"dup_unexplained={r['dup_unexplained']} concurrent={r['concurrent']} "
                  f"dup_complete={r['dup_complete']} ({r['secs']}s)", flush=True)
        else:
            print(f"[{i}/{len(plan)}] {fault} seed {seed}: INVALID, {r['note']} (worker stderr in {r['out']})", flush=True)
    verdicts = summarize(a, settings, rows)
    warnings = qadvice.config_warnings(a.preset, settings, a.broker)
    code = exit_code(verdicts)
    secs = round(time.time() - t0)
    print("\n" + render_table(verdicts))
    for w in warnings:
        print("warning: " + w)
    for v in verdicts:
        for t in v["advice"]:
            print(f"advice ({v['fault']}): {t}")
    print(f"\n{'FAIL' if code == 1 else 'could not run' if code == 2 else 'pass'} in {secs}s (exit {code})")
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a") as f:
            f.write(render_markdown(a, settings, verdicts, warnings, code))
    if a.json:
        with open(a.json, "w") as f:
            json.dump(dict(preset=a.preset, broker=a.broker, settings=settings, exit_code=code,
                           seconds=secs, warnings=warnings, faults=verdicts), f, indent=1)
    if a.junit:
        with open(a.junit, "w") as f:
            f.write(render_junit(a, verdicts, secs))
    return code
