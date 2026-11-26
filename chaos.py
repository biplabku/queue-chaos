#!/usr/bin/env python3
"""queue-chaos: fault-injection checker for background job queues.

Runs worker processes of a queue adapter, injects faults (worker crash, worker
pause, broker restart), and checks every job's execution history:

  lost              job never completed
  dup_complete      job completed more than once
  concurrent        two executions of the same job overlapped in time while both
                    workers were alive and responsive (implementation bug)
  lease_overlap     overlap caused by the first worker being paused longer than the
                    lease/stuck timeout; inherent to lease-based queues, reported
                    separately so it is never counted as a bug
  redelivered       job restarted after its worker was killed (expected under
                    at-least-once; reported, not a failure)

Standard library only. See README.md for the adapter protocol.
"""
import argparse, json, os, random, signal, subprocess, sys, threading, time
from collections import defaultdict

BACKENDS = {
    "redis": dict(image="redis:7.2", port=6390, inner=6379, env={},
                  url="redis://127.0.0.1:6390"),
    "postgres": dict(image="postgres:16", port=5440, inner=5432,
                     env={"POSTGRES_PASSWORD": "chaos", "POSTGRES_DB": "chaos"},
                     url="postgres://postgres:chaos@127.0.0.1:5440/chaos"),
}
CHECKER_VERSION = "0.2"  # bump whenever classification logic changes; report.py never pools versions
now_ms = lambda: int(time.time() * 1000)


def sh(*cmd, check=True):
    return subprocess.run(cmd, check=check, capture_output=True, text=True)


def start_backend(name):
    b = BACKENDS[name]
    cname = f"queue-chaos-{name}"
    sh("docker", "rm", "-f", cname, check=False)
    envs = sum([["-e", f"{k}={v}"] for k, v in b["env"].items()], [])
    sh("docker", "run", "-d", "--name", cname, "-p", f"{b['port']}:{b['inner']}", *envs, b["image"])
    probe = (["redis-cli", "ping"] if name == "redis" else ["pg_isready", "-U", "postgres"])
    for _ in range(60):
        if sh("docker", "exec", cname, *probe, check=False).returncode == 0:
            time.sleep(1 if name == "redis" else 2)
            return cname, b["url"]
        time.sleep(0.5)
    sys.exit(f"{name} did not become ready")


def sig(p, signum):
    """Signal the worker's whole process group."""
    try:
        os.killpg(p.pid, signum)
    except (ProcessLookupError, PermissionError, AttributeError, TypeError):
        pass


class _Exited:
    """Placeholder for a worker that exited and is not restarted."""
    returncode = 0
    def poll(self): return None   # already recorded
    def send_signal(self, _): pass
    def kill(self): pass
    def wait(self): pass


class Run:
    def __init__(self, a, url):
        self.a, self.url = a, url
        self.events, self.lock = [], threading.Lock()
        self.procs = {}          # slot -> (wid, Popen)
        self.exits = []          # (wid, returncode, ms, stderr tail) for workers that exited on their own
        self.incarnation = defaultdict(int)
        self.env = dict(os.environ, CHAOS_BACKEND=a.backend, CHAOS_URL=url,
                        CHAOS_STUCK_MS=str(a.stuck_ms), CHAOS_CONCURRENCY=str(a.concurrency))

    def log(self, *ev):
        with self.lock:
            self.events.append(ev)

    def spawn(self, slot):
        self.incarnation[slot] += 1
        wid = f"w{slot}.{self.incarnation[slot]}"
        os.makedirs(self.a.out, exist_ok=True)
        err = open(f"{self.a.out}/worker-{wid}.stderr", "w")
        # own process group: faults hit the worker and any children (prefork pools),
        # like a container kill would
        p = subprocess.Popen([self.a.adapter, "work", wid], stdout=subprocess.PIPE,
                             stderr=err, text=True, env=self.env, start_new_session=True)
        self.procs[slot] = (wid, p)
        threading.Thread(target=self.read, args=(p,), daemon=True).start()

    def read(self, p):
        for line in p.stdout:
            parts = line.split()
            if len(parts) == 4 and parts[0] in ("START", "END"):
                self.log(parts[0], int(parts[1]), parts[2], int(parts[3]))

    def inject(self, cname):
        slot = random.randrange(self.a.workers)
        wid, p = self.procs[slot]
        f = self.a.fault
        if f == "kill":
            sig(p, signal.SIGKILL); p.wait()
            self.log("KILL", -1, wid, now_ms())
            self.spawn(slot)
        elif f == "pause":
            sig(p, signal.SIGSTOP)
            self.log("PAUSE", -1, wid, now_ms())
            time.sleep(self.a.pause_s)
            sig(p, signal.SIGCONT)
            self.log("RESUME", -1, wid, now_ms())
        elif f == "broker-restart":
            self.log("BROKER_DOWN", -1, "-", now_ms())
            sh("docker", "restart", cname)
            self.log("BROKER_UP", -1, "-", now_ms())

    def check_exits(self):
        for slot, (wid, p) in list(self.procs.items()):
            if p.poll() is not None:
                self.log("EXIT", -1, wid, now_ms())
                tail = open(f"{self.a.out}/worker-{wid}.stderr").read()[-300:].strip()
                self.exits.append((wid, p.returncode, now_ms(), tail))
                if self.a.supervise:
                    self.spawn(slot)
                else:
                    self.procs[slot] = (wid, _Exited())

    def done(self):
        with self.lock:
            return len({e[1] for e in self.events if e[0] == "END"}) >= self.a.jobs

    def go(self, cname):
        a = self.a
        n_long = a.jobs // a.long_every if a.long_every else 0
        split = a.jobs - n_long
        enq = lambda *x: subprocess.run([a.adapter, "enqueue", *map(str, x)], env=self.env, check=True)
        enq(0, split, a.work_ms)
        if n_long:  # long jobs (longer than the stuck timeout) take the last ids
            enq(split, a.jobs, a.long_ms)
        for s in range(a.workers):
            self.spawn(s)
        t0 = time.time()
        next_fault = t0 + a.fault_every
        while time.time() - t0 < a.fault_window + a.drain:
            self.check_exits()
            if self.done():
                break
            if a.fault != "none" and time.time() < t0 + a.fault_window and time.time() >= next_fault:
                self.inject(cname)
                # jitter (seeded) so different seeds hit different execution points
                next_fault = time.time() + a.fault_every * random.uniform(0.5, 1.5)
            time.sleep(0.1)
        time.sleep(1.0)  # let in-flight END lines arrive
        for _, p in self.procs.values():
            sig(p, signal.SIGCONT); sig(p, signal.SIGKILL)
        self.end_ms = now_ms()


def dump_broker(backend, cname):
    """Key/table sizes at the end of the run, so leftover jobs can be located."""
    out = []
    if backend == "redis":
        keys = sh("docker", "exec", cname, "redis-cli", "--scan", check=False).stdout.split()
        for k in sorted(keys):
            if ":meta:" in k:
                continue
            t = sh("docker", "exec", cname, "redis-cli", "type", k, check=False).stdout.strip()
            cmd = {"list": "llen", "zset": "zcard", "set": "scard", "hash": "hlen"}.get(t)
            n = sh("docker", "exec", cname, "redis-cli", cmd, k, check=False).stdout.strip() if cmd else "-"
            out.append(f"{k}\t{t}\t{n}")
    elif backend == "postgres":
        q = ("SELECT relname, n_live_tup FROM pg_stat_user_tables ORDER BY relname")
        res = sh("docker", "exec", cname, "psql", "-U", "postgres", "-d", "chaos", "-At", "-F", "\t", "-c", q, check=False)
        out = res.stdout.strip().splitlines()
    return out


def analyze(events, jobs, end_ms, stuck_ms):
    # a worker that was killed OR exited on its own stops executing at that moment
    killed = {e[2]: e[3] for e in events if e[0] in ("KILL", "EXIT")}
    pauses = defaultdict(list)   # wid -> [(pause_ts, resume_ts)]
    for kind, _, wid, ts in sorted(events, key=lambda e: e[3]):
        if kind == "PAUSE": pauses[wid].append([ts, end_ms])
        elif kind == "RESUME" and pauses[wid]: pauses[wid][-1][1] = ts

    def paused_past_lease(x, other_start):
        # x's worker froze (longer than the lease) after x started and before the other began
        return any(p0 >= x[1] and p0 <= other_start and p1 - p0 > stuck_ms for p0, p1 in pauses[x[0]])
    execs = defaultdict(list)    # job -> [[wid, start, end]]
    for kind, job, wid, ts in sorted(events, key=lambda e: e[3]):
        if kind == "START":
            execs[job].append([wid, ts, None])
        elif kind == "END":
            for x in reversed(execs[job]):
                if x[0] == wid and x[2] is None:
                    x[2] = ts; break
    res = dict(jobs=jobs, completed_once=0, lost=[], dup_complete=[], concurrent=[], lease_overlap=[], redelivered=[])
    for j in range(jobs):
        xs = execs.get(j, [])
        ends = sum(1 for x in xs if x[2] is not None)
        if ends == 0: res["lost"].append(j)
        elif ends == 1: res["completed_once"] += 1
        else: res["dup_complete"].append(j)
        if any(x[2] is None and x[0] in killed for x in xs) and len(xs) > 1:
            res["redelivered"].append(j)
        # interval of an execution: until END, else until its worker was killed, else run end
        iv = [(x[1], x[2] or killed.get(x[0], end_ms)) for x in xs]
        pairs = [(i, k) for i in range(len(iv)) for k in range(i + 1, len(iv))
                 if iv[i][0] < iv[k][1] and iv[k][0] < iv[i][1]]
        bug = [(i, k) for i, k in pairs
               if not (paused_past_lease(xs[i], xs[k][1]) or paused_past_lease(xs[k], xs[i][1]))]
        if bug: res["concurrent"].append(j)
        elif pairs: res["lease_overlap"].append(j)
    return res


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--adapter", required=True, help="path to adapter binary")
    ap.add_argument("--backend", choices=BACKENDS, default="redis")
    ap.add_argument("--fault", choices=["none", "kill", "pause", "broker-restart"], default="none")
    ap.add_argument("--jobs", type=int, default=200)
    ap.add_argument("--work-ms", type=int, default=300)
    ap.add_argument("--long-every", type=int, default=0, help="every Nth job is long (0 = none)")
    ap.add_argument("--long-ms", type=int, default=6000)
    ap.add_argument("--workers", type=int, default=3)
    ap.add_argument("--concurrency", type=int, default=4)
    ap.add_argument("--stuck-ms", type=int, default=2000, help="queue's stuck/visibility timeout")
    ap.add_argument("--fault-every", type=float, default=3.0)
    ap.add_argument("--pause-s", type=float, default=5.0)
    ap.add_argument("--fault-window", type=float, default=20.0)
    ap.add_argument("--drain", type=float, default=40.0)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--supervise", action="store_true",
                    help="restart workers that exit on their own (like systemd/k8s would)")
    ap.add_argument("--out", default="results")
    a = ap.parse_args()
    random.seed(a.seed)
    cname, url = start_backend(a.backend)
    r = Run(a, url)
    try:
        r.go(cname)
    finally:
        broker_state = dump_broker(a.backend, cname)
        sh("docker", "rm", "-f", cname, check=False)
    res = analyze(r.events, a.jobs, r.end_ms, a.stuck_ms)
    os.makedirs(a.out, exist_ok=True)
    tag = f"{a.backend}-{a.fault}-seed{a.seed}-{int(time.time())}"
    with open(f"{a.out}/{tag}.events.tsv", "w") as f:
        f.writelines("\t".join(map(str, e)) + "\n" for e in sorted(r.events, key=lambda e: e[3]))
    with open(f"{a.out}/{tag}.broker.txt", "w") as f:
        f.write("\n".join(broker_state) + "\n")
    with open(f"{a.out}/{tag}.json", "w") as f:
        json.dump(dict(checker_version=CHECKER_VERSION, mode=os.environ.get("CHAOS_MODE", ""),
                       config=vars(a), result=res, worker_exits=r.exits), f, indent=1)
    print(f"{tag}: jobs={a.jobs} completed_once={res['completed_once']} lost={len(res['lost'])} "
          f"dup_complete={len(res['dup_complete'])} concurrent={len(res['concurrent'])} "
          f"lease_overlap={len(res['lease_overlap'])} "
          f"redelivered={len(res['redelivered'])} worker_exits={len(r.exits)}")
    for wid, rc, _, tail in r.exits[:2]:
        print(f"  exit {wid} rc={rc}: {tail.splitlines()[-1] if tail else ''}")
    return 1 if res["lost"] or res["concurrent"] else 0


if __name__ == "__main__":
    sys.exit(main())
