#!/usr/bin/env python3
"""Adversarial search mode for queue-chaos.

Draws random fault schedules (fault type or mix, count, timing, durations, phase trigger, term scope, long jobs,
concurrency) for libraries and faults that were CLEAN in the study, runs chaos.py, flags anomalies, and shrinks
each flagged config to a smaller one that still reproduces. Documented/known (library, fault) losses from the
paper table are excluded from the draw so the search does not rediscover them.

Usage: python3 tools/search.py --trials 40 [--libs bullmq,river] [--seed 1] [--out results-search]
Outputs: <out>/trials.tsv (one line per run), <out>/flagged.md (shrunk repro configs). One run at a time.
"""
import argparse, json, os, random, re, shlex, subprocess, time

LIBS = {  # name: (chaos.py args, faults whose anomalies are documented/known -> excluded from the draw)
    "bullmq":   ("--adapter adapters/bullmq/adapter", set()),
    "asynq":    ("--adapter adapters/hibiken-asynq/adapter", set()),
    "faktory":  ("--adapter adapters/faktory/adapter --backend faktory", set()),
    "river":    ("--adapter adapters/river/adapter --backend postgres", set()),
    "oban":     ("--adapter adapters/oban/adapter --backend postgres", set()),
    "pg-boss":  ("--adapter adapters/pg-boss/adapter --backend postgres", set()),
    "rq":       ("--adapter adapters/rq/adapter --workers 6 --concurrency 1 --supervise", set()),
    "dramatiq": ("--adapter adapters/dramatiq/adapter", {"broker-restart"}),
    "good_job": ("--adapter adapters/good_job/adapter --backend postgres --supervise", {"broker-restart"}),
    "celery-reliable": ("--adapter adapters/celery/adapter", {"partition"}),
}
ENV = {"celery-reliable": {"CHAOS_MODE": "reliable"}}
BASE_FAULTS = ["kill", "term", "pause", "broker-restart", "partition", "clockjump"]
BAD = ["lost", "dup_unexplained", "concurrent", "worker_exits"]  # explained redeliveries are expected, not flagged


def draw(rng, lib):
    allowed = [f for f in BASE_FAULTS if f not in LIBS[lib][1]]
    c = {"fault": rng.choice(allowed + ["mix"] * 2), "faults": rng.choice([1, 2, 3, 5, 8]),
         "fault-window": rng.choice([20, 30, 60]), "pause-s": rng.choice([5, 12, 15, 30]),
         "partition-s": rng.choice([2, 5, 15, 30]), "grace-s": rng.choice([0.5, 2, 10]),
         "stuck-ms": 10000, "rate": 20, "drain": 150, "seed": rng.randrange(1, 10**6)}
    if c["fault"] == "mix":
        k = rng.sample([f for f in allowed if f != "clockjump"], rng.choice([2, 3]))
        c["mix"] = ",".join(k)
    if c["fault"] in ("kill", "term", "pause") and rng.random() < 0.4:
        c["phase"] = rng.choice(["start", "end"]); c["phase-delay-ms"] = rng.choice([0, 5, 50, 300])
    if "term" in (c["fault"], c.get("mix", "")) and rng.random() < 0.5:
        c["term-scope"] = "main"
    if rng.random() < 0.3:
        c["long-every"] = 4; c["long-ms"] = 8000  # must stay below the 10 s lease, else re-runs are expected
    if c["fault"] == "clockjump":
        c["skew"] = True; c["skew-s"] = rng.choice(["30", "-30", "120", "-120"])
    if "--concurrency" not in LIBS[lib][0]:
        c["concurrency"] = rng.choice([1, 4, 8])
    return c


def argv(lib, c):
    a = shlex.split(LIBS[lib][0])
    if "--workers" not in a: a += ["--workers", "3"]
    for k, v in c.items():
        if v is True: a.append("--" + k)
        else: a += ["--" + k, str(v)]
    return a


def run(lib, c, out):
    d = os.path.join(out, lib, f"r{int(time.time() * 1000)}"); os.makedirs(d, exist_ok=True)
    env = {**os.environ, **ENV.get(lib, {})}
    try:
        p = subprocess.run(["python3", "chaos.py", *argv(lib, c), "--out", d], capture_output=True, text=True,
                           env=env, timeout=900)
        line = next((l for l in p.stdout.splitlines() if "jobs=" in l or "INVALID" in l), (p.stderr or "")[-200:])
    except subprocess.TimeoutExpired:
        line = "TIMEOUT"
    m = {k: int(v) for k, v in re.findall(r"(\w+)=(\d+)", line)}
    bad = {k: m[k] for k in BAD if m.get(k, 0) > 0}
    if "INVALID" in line or "TIMEOUT" in line or not m: bad["invalid"] = 1
    return bad, line.strip(), d


def shrink(lib, c, sig, out, log):
    """Greedy: fewer faults, single fault type, no phase/long jobs. Keep a step if 1 of 2 seeds reproduces sig."""
    cur = dict(c)
    steps = []
    while cur["faults"] > 1: steps.append(("faults", max(1, cur["faults"] // 2))); cur["faults"] = steps[-1][1]
    cur = dict(c)
    cand = [("faults", v) for _, v in steps]
    if c["fault"] == "mix": cand += [("fault", k) for k in c["mix"].split(",")]
    for k in ("phase", "long-every", "term-scope"):
        if k in c: cand.append((k, None))
    for k, v in cand:
        t = dict(cur)
        if v is None:
            t.pop(k, None); t.pop(k + "-delay-ms", None) if k == "phase" else None; t.pop("long-ms", None) if k == "long-every" else None
        else:
            t[k] = v
            if k == "fault": t.pop("mix", None)
        for s in (t["seed"], t["seed"] + 1000):
            bad, line, d = run(lib, {**t, "seed": s}, out); log(lib, {**t, "seed": s}, bad, line, d, "shrink")
            if sig & set(bad):
                cur = {**t, "seed": s}; break
    return cur


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--trials", type=int, default=40); ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--libs", default=",".join(LIBS)); ap.add_argument("--out", default="results-search")
    a = ap.parse_args()
    rng = random.Random(a.seed); libs = a.libs.split(","); os.makedirs(a.out, exist_ok=True)
    tsv = open(os.path.join(a.out, "trials.tsv"), "a")

    def log(lib, c, bad, line, d, kind):
        tsv.write("\t".join([time.strftime("%H:%M:%S"), kind, lib, json.dumps(c, sort_keys=True), json.dumps(bad), d, line]) + "\n"); tsv.flush()

    for i in range(a.trials):
        lib = libs[i % len(libs)]; c = draw(rng, lib)
        bad, line, d = run(lib, c, a.out); log(lib, c, bad, line, d, "trial")
        sig = set(bad) - {"invalid"}
        if sig:
            small = shrink(lib, c, sig, a.out, log)
            with open(os.path.join(a.out, "flagged.md"), "a") as f:
                f.write(f"- {time.strftime('%F %T')} **{lib}** {sorted(sig)}\n  - original: `{json.dumps(c, sort_keys=True)}`\n"
                        f"  - shrunk: `python3 chaos.py {' '.join(argv(lib, small))}`\n  - run dir: {d}\n")
    tsv.write("# DONE\n"); tsv.close()


if __name__ == "__main__":
    main()
