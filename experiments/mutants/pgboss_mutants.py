"""Seeded-bug suite for pg-boss 12.40.0 (second library for D11; Postgres-backed, SQL in dist/plans.js).
Each mutant is ONE classic delivery bug applied to a private copy of adapters/pg-boss.
Usage: python3 pgboss_mutants.py build -> experiments/mutants/work-pgboss/<id>/adapter (gitignored)
Every edit must match exactly once; the build checks that the file Node loads is the patched one."""
import os, shutil, subprocess, sys
ROOT = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(ROOT, "..", "..", "adapters", "pg-boss")
P = "node_modules/pg-boss/dist/plans.js"
MUTANTS = {
  "P01-fetch-no-skip-locked": ("fetch claims rows without FOR UPDATE SKIP LOCKED", "dup/concurrent, any run",
      [("const lockClause = noSkipLocked ? '' : 'FOR UPDATE OF j SKIP LOCKED';", "const lockClause = '';")]),
  "P02-no-heartbeat-sweep": ("jobs whose worker died are never failed by the heartbeat sweep", "lost under kill",
      [("            AND (heartbeat_on + heartbeat_seconds * interval '1s') < ${schema}.job_now()", "            AND false")]),
  "P03-heartbeat-expires-at-once": ("heartbeat deadline computed with 0 s", "dup/concurrent, any run",
      [("            AND (heartbeat_on + heartbeat_seconds * interval '1s') < ${schema}.job_now()",
        "            AND (heartbeat_on + 0 * interval '1s') < ${schema}.job_now()")]),
  "P04-complete-leaves-active": ("complete() does not move the job out of active", "dup after the heartbeat timeout, any run",
      [("        state = '${JOB_STATES.completed}',\n        output = $3::jsonb,", "        output = $3::jsonb,")]),
  "P05-fetch-leaves-created": ("fetch does not mark the job active", "dup, any run",
      [("        state = '${JOB_STATES.active}',\n        started_on = ${schema}.job_now(),",
        "        state = '${JOB_STATES.created}',\n        started_on = ${schema}.job_now(),")]),
  "P06-touch-noop": ("heartbeat touch does not move heartbeat_on", "concurrent with jobs longer than the heartbeat",
      [("      SET heartbeat_on = ${schema}.job_now()\n      WHERE name = $1\n        AND id = ANY($2::uuid[])",
        "      SET heartbeat_on = heartbeat_on\n      WHERE name = $1\n        AND id = ANY($2::uuid[])")]),
  "PC0-control-batch-1": ("control: expiry sweep batch size 1 (sweep repeats while a batch is full)", "clean",
      [("export const EXPIRY_BATCH_SIZE = 1000;", "export const EXPIRY_BATCH_SIZE = 1;")]),
}
def build():
    work = os.path.join(ROOT, "work-pgboss"); os.makedirs(work, exist_ok=True)
    for mid, (_, _, edits) in MUTANTS.items():
        dst = os.path.join(work, mid)
        if os.path.exists(dst): shutil.rmtree(dst)
        shutil.copytree(SRC, dst, symlinks=True)
        p = os.path.join(dst, P); s = open(p).read()
        for old, new in edits:
            k = s.count(old); assert k == 1, f"{mid}: expected 1 match, got {k}"; s = s.replace(old, new)
        open(p, "w").write(s)
        loaded = subprocess.run(["node", "--input-type=module", "-e", "console.log(import.meta.resolve('pg-boss'))"],
                                cwd=dst, capture_output=True, text=True).stdout.strip()
        assert loaded.startswith("file://" + os.path.realpath(dst)), f"{mid}: Node loads {loaded}"
        assert open(p).read() != open(os.path.join(SRC, P)).read()
        print("built", mid)
if __name__ == "__main__":
    build() if sys.argv[1:] == ["build"] else print(*(f"{k}: {v[0]} -> {v[1]}" for k, v in MUTANTS.items()), sep="\n")
