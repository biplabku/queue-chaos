#!/usr/bin/env python3
"""Concurrency-limit check (feature mode). With a limit of 1 per key (key = job id % K), no two executions of jobs that
share a key may overlap in time. Reads <dir>/*.events.tsv (kind id wid ts). An execution with no END ends at its
worker's KILL/EXIT (process gone) or at the end of the log. Usage: keycheck.py K DIR [DIR...] -> one line per dir."""
import sys, glob, collections
K = int(sys.argv[1])
for d in sys.argv[2:]:
    for f in glob.glob(f"{d}/*.events.tsv"):
        ev = [l.rstrip("\n").split("\t") for l in open(f) if l.count("\t") >= 3]
        last = max(int(e[3]) for e in ev); gone = {}
        for k, i, w, t in ev:
            if k in ("KILL", "EXIT"): gone.setdefault(w, int(t))
        open_, runs = {}, []
        for k, i, w, t in ev:
            if k == "START": open_[(i, w)] = int(t)
            elif k in ("END", "CANCEL") and (i, w) in open_: runs.append((int(i), w, open_.pop((i, w)), int(t)))
        for (i, w), s in open_.items(): runs.append((int(i), w, s, gone.get(w, last)))
        by = collections.defaultdict(list)
        for r in runs: by[r[0] % K].append(r)
        bad = []
        for key, rs in by.items():
            rs.sort(key=lambda r: r[2])
            for a, b in zip(rs, rs[1:]):
                if b[2] < a[3] - 5:  # 5 ms tolerance for clock granularity
                    bad.append((key, a[0], b[0], a[3] - b[2]))
        print(f"{f}: runs={len(runs)} keys={len(by)} overlaps={len(bad)}" + (f" e.g. key={bad[0][0]} jobs {bad[0][1]},{bad[0][2]} overlap {bad[0][3]} ms" if bad else ""))
