#!/usr/bin/env python3
"""Flag runs whose event timeline overlaps a host sleep (macOS pmset log).

A host sleep freezes workers, broker and checker clocks unevenly, so such a run is invalid
(seen 2026-12-05: D12b row 7 fixed-none, 950 s gap = Mac asleep 13:59:40-14:15:32).
Usage: tools/sleepcheck.py results-dir [results-dir ...]   (prints only flagged runs + a count)
"""
import glob, os, re, subprocess, sys
from datetime import datetime

def sleeps():
    out = subprocess.run(["pmset", "-g", "log"], capture_output=True, text=True, errors="replace").stdout
    iv, start = [], None
    for line in out.splitlines():
        m = re.match(r"(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d [-+]\d{4}) (Sleep|Wake|DarkWake) {2,}", line)
        if not m:
            continue
        t = datetime.strptime(m.group(1), "%Y-%m-%d %H:%M:%S %z").timestamp()
        if m.group(2) == "Sleep":
            start = start or t
        elif start:
            iv.append((start, t)); start = None
    return iv

def main(dirs):
    iv = sleeps()
    oldest = iv[0][0] if iv else None
    flagged = checked = unknown = 0
    for d in dirs:
        for ev in sorted(glob.glob(os.path.join(d, "**", "*.events.tsv"), recursive=True)):
            ts = sorted(int(l.split("\t")[3]) / 1000 for l in open(ev) if l.count("\t") >= 3)
            if not ts:
                continue
            checked += 1
            if oldest and ts[0] < oldest:
                unknown += 1
                continue
            hits = [(a, b) for a, b in iv if a < ts[-1] and b > ts[0]]
            gap = max((y - x for x, y in zip(ts, ts[1:])), default=0)
            if hits:
                flagged += 1
                s = sum(min(b, ts[-1]) - max(a, ts[0]) for a, b in hits)
                print(f"SLEEP {os.path.dirname(ev)}  slept={s:.0f}s maxgap={gap:.0f}s")
    print(f"checked={checked} flagged={flagged} older_than_pmset_log={unknown}")

if __name__ == "__main__":
    main(sys.argv[1:] or ["."])
