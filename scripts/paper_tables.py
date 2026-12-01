#!/usr/bin/env python3
"""Re-score every saved run with the current checker and print the paper's run-count and CI tables.

Usage: python3 scripts/paper_tables.py [--md] [--changes] [--subdir] [--contracts] [results_dir ...]
  --contracts: apply each queue's documented guarantee (docs/contracts.json); adds a lost_by_contract column.
  --subdir: group by first subdirectory (seed suffix dropped), e.g. the D12 table:
            python3 scripts/paper_tables.py --subdir results-historical
  default dirs: every results*/ except archive/contaminated/invalid/*bug* dirs.
Each run is re-analysed from its .events.tsv with chaos.analyze(), so runs recorded under older
checker versions are reported under the current one (CHECKER_VERSION in chaos.py).
Mutant and historical-bug runs (detection-power experiments) are counted separately.
"""
import glob, json, os, re, sys
from collections import defaultdict

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import chaos  # noqa: E402
from report import wilson, CLASSES, queue_name as _qn  # noqa: E402


def queue_name(cfg):
    q = _qn(cfg)
    if q == "?":
        m = re.search(r"chaos-adapter-([\w-]+)", cfg.get("adapter", ""))
        q = m.group(1) if m else "?"
    return q

SKIP = re.compile(r"archive|contaminated|invalid|bug")
SEPARATE = re.compile(r"mutants|historical")


def parse_events(path):
    evs = []
    for line in open(path):
        p = line.rstrip("\n").split("\t")
        if len(p) < 4:
            continue
        try: p[1] = int(p[1])
        except ValueError: pass
        evs.append((p[0], p[1], p[2], int(p[3])))
    return evs


CONTRACTS = {}


def contract_for(cfg, mode):
    q = queue_name(cfg)
    c = CONTRACTS.get(f"{q}/{mode}") or CONTRACTS.get(q) or {}
    return c.get("contract", "at-least-once")


def rescore(jf):
    r = json.load(open(jf))
    ev = jf[:-5] + ".events.tsv"
    if not os.path.exists(ev):
        return r, None
    res = chaos.analyze(parse_events(ev), r["jobs_enqueued"], r["end_ms"], r["config"].get("stuck_ms", 10000),
                         contract_for(r["config"], r.get("mode", "")))
    return r, res


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    md, show_changes = "--md" in sys.argv, "--changes" in sys.argv
    if "--contracts" in sys.argv:  # apply documented guarantees from docs/contracts.json
        CONTRACTS.update({k: v for k, v in json.load(open(os.path.join(ROOT, "docs", "contracts.json"))).items()
                          if not k.startswith("_")})
    dirs = args or sorted(d for d in glob.glob(os.path.join(ROOT, "results*")) if not SKIP.search(os.path.basename(d)))
    groups = defaultdict(lambda: {"runs": 0, "jobs": 0, **{c: 0 for c in CLASSES + ["lost_by_contract"]}})
    per_dir, changes, invalid, noevents, sep = {}, [], 0, 0, 0
    for d in dirs:
        n = 0
        for jf in glob.glob(os.path.join(d, "**", "*.json"), recursive=True):
            if jf.endswith(".used") or "/." in jf or not os.path.isfile(jf) or re.search(r"invalid|contaminated", os.path.relpath(jf, d)):
                continue
            try:
                r, res = rescore(jf)
            except (KeyError, ValueError, json.JSONDecodeError):
                continue
            if res is None:
                noevents += 1; continue
            if r["jobs_enqueued"] == 0 or res["completed_once"] + len(res["dup_complete"]) == 0:
                invalid += 1; continue
            n += 1
            if SEPARATE.search(os.path.basename(d)) and "--subdir" not in sys.argv:
                sep += 1; continue
            old = r.get("result", {})
            diff = {c: (len(old.get(c, [])), len(res[c])) for c in CLASSES if len(old.get(c, [])) != len(res[c])}
            if diff:
                changes.append((os.path.relpath(jf, ROOT), r.get("checker_version"), diff))
            c = r["config"]
            fault = c.get("fault", "?") + (f"-{c['phase']}" if c.get("phase") not in (None, "", "any") else "")
            exp = os.path.basename(d).replace("results-", "")
            if "--subdir" in sys.argv:
                exp = re.sub(r"-s\d+$", "", os.path.relpath(jf, d).split("/")[0])
            g = groups[(exp, queue_name(c), c.get("backend", "?"), r.get("mode", "") or "-", fault)]
            g["runs"] += 1; g["jobs"] += r["jobs_enqueued"]
            for k in CLASSES + ["lost_by_contract"]:
                g[k] += len(res.get(k, []))
        per_dir[os.path.relpath(d, ROOT)] = n
    total = sum(per_dir.values())
    print(f"checker {chaos.CHECKER_VERSION}: {total} valid runs ({total - sep} fault-matrix, {sep} mutant/historical), "
          f"{invalid} invalid skipped, {noevents} without events log")
    for d, n in per_dir.items():
        if n: print(f"  {d}: {n}")
    print(f"verdict changes vs stored result: {len(changes)} runs")
    if show_changes:
        for f, v, diff in changes:
            print(f"  {f} (was {v}): " + ", ".join(f"{k} {a}->{b}" for k, (a, b) in diff.items()))
    cls = ["lost", "concurrent", "dup_unexplained", "lease_overlap"] + (["lost_by_contract"] if CONTRACTS else [])
    sepc, end = (" | ", " |") if md else ("  ", "")
    hdr = ["exp", "queue", "backend", "mode", "fault", "runs", "jobs"] + [f"{k} (95% CI %)" for k in cls]
    print()
    print(("| " if md else "") + sepc.join(hdr) + end)
    if md: print("|" + "---|" * len(hdr))
    for key in sorted(groups):
        g = groups[key]
        cells = []
        for k in cls:
            lo, hi = wilson(g[k], g["jobs"])
            cells.append(f"{g[k]} [{100*lo:.2f}-{100*hi:.2f}]" if g[k] else "0")
        print(("| " if md else "") + sepc.join(list(key) + [str(g["runs"]), str(g["jobs"])] + cells) + end)


if __name__ == "__main__":
    main()
