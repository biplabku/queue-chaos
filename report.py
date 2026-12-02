#!/usr/bin/env python3
"""Aggregate queue-chaos result files into a table with 95% confidence intervals.

Usage: python3 report.py [results_dir ...] [--csv PATH] (default: every results*/ directory)

Rows are grouped by (queue, backend, mode, fault). Each failure class is reported as
jobs_affected / jobs_total over all runs in the group, with a Wilson score interval.
Treat it as descriptive: jobs within one run are not independent, so the
interval is narrower than a per-run analysis would give.
"""
import argparse
import csv
import glob
import json
import math
import os
import re
from collections import defaultdict

CHECKER_VERSION = os.environ.get("CHECKER_VERSION", "0.3")  # e.g. CHECKER_VERSION=0.2 for the v0.2 table
CLASSES = ["lost", "concurrent", "dup_complete", "dup_unexplained", "lease_overlap", "redelivered"]


def wilson(k, n, z=1.96):
    if n == 0:
        return (0.0, 0.0)
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return (max(0.0, c - h), min(1.0, c + h))


def queue_name(cfg):
    m = re.search(r"adapters/([^/]+)/", cfg.get("adapter", ""))
    return m.group(1) if m else "?"


def collect_groups(dirs):
    groups = defaultdict(lambda: {"runs": 0, "jobs": 0, "exits": 0, "faults": 0, **{c: 0 for c in CLASSES}})
    for d in dirs:
        for f in glob.glob(os.path.join(d, "*.json")):
            with open(f) as handle:
                r = json.load(handle)
            if r.get("checker_version") != CHECKER_VERSION:
                continue  # never pool runs from different checker versions
            cfg, res = r["config"], r["result"]
            mode = r.get("mode", "")
            fault = cfg["fault"] + (f" {cfg['partition_s']:g}s" if cfg["fault"] == "partition" else "")
            key = (queue_name(cfg), cfg["backend"], mode or "-", fault,
                   "supervised" if cfg.get("supervise") else "")
            g = groups[key]
            g["runs"] += 1
            g["jobs"] += res["jobs"]
            g["exits"] += len(r.get("worker_exits", []))
            g["faults"] += r.get("faults_injected", 0)
            for c in CLASSES:
                g[c] += len(res.get(c, []))
    return groups


def table_rows(groups, *, csv_output=False):
    header = ["queue", "backend", "mode", "fault", "runs", "faults/run", "jobs"]
    for name in CLASSES:
        header.append(name)
        if csv_output:
            header.extend([name + "_low", name + "_high"])
    yield header + ["worker_exits"]

    for key in sorted(groups):
        g = groups[key]
        q, b, m, f, sup = key
        fpr = f"{g['faults']/g['runs']:.1f}" if CHECKER_VERSION >= "0.3" else "n/a"
        cells = [q, b, m, f + (" (" + sup + ")" if sup else ""), g["runs"], fpr, g["jobs"]]
        for c in CLASSES:
            k, n = g[c], g["jobs"]
            lo, hi = wilson(k, n)
            rate = 100 * k / n if n else 0.0
            if csv_output:
                cells.extend([f"{rate:.1f}", f"{100*lo:.1f}", f"{100*hi:.1f}"])
            else:
                cells.append(f"{rate:.1f}% [{100*lo:.1f}–{100*hi:.1f}]" if k else "0")
        yield cells + [g["exits"]]


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("dirs", nargs="*", help="result directories (defaults to results*/)")
    parser.add_argument("--csv", metavar="PATH", help="also write CSV with rate, low and high as percentages")
    args = parser.parse_intermixed_args()
    groups = collect_groups(args.dirs or sorted(d for d in glob.glob("results*") if "archive" not in d))
    rows = table_rows(groups)
    header = next(rows)
    print("| " + " | ".join(header) + " |")
    print("|" + "---|" * len(header))
    for row in rows:
        print("| " + " | ".join(map(str, row)) + " |")
    if args.csv:
        with open(args.csv, "w", encoding="utf-8", newline="") as handle:
            csv.writer(handle).writerows(table_rows(groups, csv_output=True))


if __name__ == "__main__":
    main()
