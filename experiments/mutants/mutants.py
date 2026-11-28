"""Seeded-bug suite for BullMQ 6.7.10 (external queue, not the author's crate).
Each mutant is ONE classic delivery bug, applied to a private copy of adapters/bullmq.
Usage: python3 mutants.py build   -> experiments/mutants/work/<id>/adapter (gitignored)
Every edit must match exactly once, so a BullMQ upgrade cannot silently produce a no-op mutant."""
import os, re, shutil, subprocess, sys

ROOT = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(ROOT, "..", "..", "adapters", "bullmq")
D = "node_modules/bullmq/dist/esm/"
STALL, ACTIVE, FIN = D + "scripts/moveStalledJobsToWait-9.js", D + "scripts/moveToActive-11.js", D + "scripts/moveToFinished-14.js"
REQ = re.compile(r'( *)moveJobToWait\(metaKey, activeKey, waitKey, pausedKey, markerKey, eventStreamKey, jobId,\s*"RPUSH"\)')

# id: (bug class, expected detection, [(file, old-or-regex, new, count)])
MUTANTS = {
  "M01-stall-ignores-lock": ("stalled check ignores a live lock", "dup/concurrent, any run",
      [(STALL, 'if (rcall("EXISTS", jobKey .. ":lock") == 0) then', "if true then", 1)]),
  "M02-stall-drops-job": ("stalled job removed from active but never requeued", "lost under kill",
      [(STALL, REQ, r"\1-- mutant: requeue dropped", 1)]),
  "M03-stall-requeues-twice": ("stalled job pushed back twice", "dup under kill",
      [(STALL, REQ, r'\1moveJobToWait(metaKey, activeKey, waitKey, pausedKey, markerKey, eventStreamKey, jobId, "RPUSH")\n\1moveJobToWait(metaKey, activeKey, waitKey, pausedKey, markerKey, eventStreamKey, jobId, "RPUSH")', 1)]),
  "M04-no-lock-renewal": ("lock never extended", "concurrent with jobs longer than the lock",
      [(D + "classes/lock-manager.js", "const erroredJobIds = await this.worker.extendJobLocks(jobIds, jobTokens, this.opts.lockDuration);", "const erroredJobIds = [];", 1)]),
  "M05-renew-first-only": ("lock renewal only for the first job of a batch", "concurrent with long jobs, concurrency > 1",
      [(D + "classes/lock-manager.js", "this.worker.extendJobLocks(jobIds, jobTokens,", "this.worker.extendJobLocks(jobIds.slice(0, 1), jobTokens.slice(0, 1),", 1)]),
  "M06-fetch-skips-active": ("fetch pops the job without recording it as active", "lost under kill",
      [(ACTIVE, 'rcall("RPOPLPUSH", waitKey, activeKey)', 'rcall("RPOP", waitKey)', 2)]),
  "M07-no-stall-checker": ("stalled-job checker never runs", "lost under kill",
      [(D + "classes/worker.js", "if (this.opts.skipStalledCheck) {", "if (true) {", 1)]),
  "M08-lock-expires-at-once": ("lock written with a 1 ms TTL", "dup/concurrent, any run",
      [(ACTIVE, "rcall(\"SET\", lockKey, opts['token'], \"PX\", opts['lockDuration'])", "rcall(\"SET\", lockKey, opts['token'], \"PX\", 1)", 1)]),
  "M09-bulk-drops-last": ("bulk enqueue drops the last job of each batch", "lost, any run",
      [(D + "classes/queue.js", "async addBulk(jobs) {", "async addBulk(jobs) {\n        jobs = jobs.slice(0, -1);", 1)]),
  "M10-control-lpush": ("CONTROL: stalled job requeued at the other end (order only)", "should NOT be detected",
      [(STALL, REQ, r'\1moveJobToWait(metaKey, activeKey, waitKey, pausedKey, markerKey, eventStreamKey, jobId, "LPUSH")', 1)]),
  "M11-complete-keeps-active": ("completion does not remove the job from the active list", "dup, any run",
      [(FIN, 'local numRemovedElements = rcall("LREM", KEYS[2], -1, jobId)', 'local numRemovedElements = (rcall("LPOS", KEYS[2], jobId) and 1 or 0)', 1)]),
  "M12-stall-limit-off-by-one": ("stall limit uses >= instead of >", "lost under kill (job failed after one stall)",
      [(STALL, "if stalledCount > maxStalledJobCount and not isRepeatableJob then", "if stalledCount >= maxStalledJobCount and not isRepeatableJob then", 1)]),
}


def build():
    work = os.path.join(ROOT, "work")
    os.makedirs(work, exist_ok=True)
    for mid, (_, _, edits) in MUTANTS.items():
        dst = os.path.join(work, mid)
        if os.path.exists(dst):
            shutil.rmtree(dst)  # rebuilt from the pristine adapter every time
        shutil.copytree(SRC, dst, symlinks=True)
        # BullMQ has no "exports" map: Node's ESM import resolves "main" = dist/cjs. Patch both builds.
        for f0, old, new, n in edits:
          for f in (f0, f0.replace("dist/esm/", "dist/cjs/")):
            p = os.path.join(dst, f)
            s = open(p).read()
            if isinstance(old, re.Pattern):
                s2, k = old.subn(new, s)
            else:
                k = s.count(old); s2 = s.replace(old, new)
            assert k == n, f"{mid}: expected {n} match(es) in {f}, got {k}"
            open(p, "w").write(s2)
        # check that the file Node actually loads differs from the pristine adapter
        r = subprocess.run(["node", "-p", "require.resolve('bullmq')"], cwd=dst, capture_output=True, text=True).stdout.strip()
        loaded = os.path.dirname(r)  # .../dist/cjs
        changed = [f for f, *_ in edits if open(os.path.join(dst, f.replace("dist/esm/", "dist/cjs/"))).read()
                   != open(os.path.join(SRC, f.replace("dist/esm/", "dist/cjs/"))).read()]
        assert loaded.endswith("dist/cjs") and changed, f"{mid}: mutation not in the loaded build ({loaded})"
        print("built", mid, "(loaded build patched:", len(changed), "file(s))")


if __name__ == "__main__":
    build() if sys.argv[1:] == ["build"] else print(*(f"{k}: {v[0]} -> {v[1]}" for k, v in MUTANTS.items()), sep="\n")
