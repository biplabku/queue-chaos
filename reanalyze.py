#!/usr/bin/env python3
"""Re-run the current checker's analysis on saved runs (events.tsv) without re-running them.

Usage: python3 reanalyze.py <in_dir> <out_dir>
Writes <out_dir>/<tag>.json stamped with the current CHECKER_VERSION; events/broker files are copied as-is.
"""
import importlib.util, json, os, shutil, sys

spec = importlib.util.spec_from_file_location("chaos", os.path.join(os.path.dirname(__file__) or ".", "chaos.py"))
chaos = importlib.util.module_from_spec(spec); spec.loader.exec_module(chaos)
src, dst = sys.argv[1], sys.argv[2]
os.makedirs(dst, exist_ok=True)
n = 0
for f in sorted(os.listdir(src)):
    if not f.endswith(".json") or " 2." in f:  # skip iCloud conflict copies
        continue
    r = json.load(open(os.path.join(src, f)))
    tag = f[:-5]
    ev = []
    for line in open(os.path.join(src, tag + ".events.tsv")):
        k, j, w, t = line.rstrip("\n").split("\t")
        ev.append((k, int(j), w, int(t)))
    end_ms = r.get("end_ms") or (max(e[3] for e in ev) + 1000)
    r["result"] = chaos.analyze(ev, r.get("jobs_enqueued", r["config"]["jobs"]), end_ms, r["config"]["stuck_ms"])
    r["checker_version"] = chaos.CHECKER_VERSION
    r["reanalyzed_from"] = os.path.basename(os.path.normpath(src))
    json.dump(r, open(os.path.join(dst, f), "w"), indent=1)
    for ext in (".events.tsv", ".broker.txt"):
        if os.path.exists(os.path.join(src, tag + ext)):
            shutil.copy(os.path.join(src, tag + ext), dst)
    n += 1
print(f"reanalyzed {n} runs with checker {chaos.CHECKER_VERSION} -> {dst}")
