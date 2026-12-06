#!/usr/bin/env python3
"""queue-chaos: fault-injection checker for background job queues.

Runs worker processes of a queue adapter, injects faults (worker crash, worker
pause, graceful shutdown/cancellation, broker restart), and checks every job's execution history:

  lost              job never completed
  dup_complete      job completed more than once
  concurrent        two executions of the same job overlapped in time while both
                    workers were alive and responsive (implementation bug)
  lease_overlap     overlap caused by the first worker being paused longer than the
                    lease/stuck timeout; inherent to lease-based queues, reported
                    separately so it is never counted as a bug
  redelivered       job restarted after its worker was killed (expected under
                    at-least-once; reported, not a failure)
  dup_unexplained   subset of dup_complete where nothing happened to the earlier
                    execution's worker (kill/exit/pause) and no broker restart
                    occurred between its END and the next START -> investigate

Standard library only. See README.md for the adapter protocol.
"""
import socket, argparse, json, os, random, re, signal, subprocess, sys, threading, time
from collections import defaultdict

BACKENDS = {
    "redis": dict(image="redis:7.2", port=6390, inner=6379, env={},
                  url="redis://127.0.0.1:6390"),
    "postgres": dict(image="postgres:16", port=5440, inner=5432,
                     env={"POSTGRES_PASSWORD": "chaos", "POSTGRES_DB": "chaos"},
                     url="postgres://postgres:chaos@127.0.0.1:5440/chaos"),
    "mongo": dict(image="mongo:7.0", port=27440, inner=27017, env={},
                  url="mongodb://127.0.0.1:27440/chaos",
                  probe=["mongosh", "--quiet", "--eval", "db.runCommand({ping: 1}).ok"]),
    # Faktory is itself the job server (no client tools in the image): readiness = TCP connect from the host
    "faktory": dict(image="contribsys/faktory:1.10.0", port=7440, inner=7419, env={},
                    url="tcp://127.0.0.1:7440", probe=None),
    # RabbitMQ (AMQP). Slow to boot, so it gets a longer readiness wait.
    "rabbitmq": dict(image="rabbitmq:3.13", port=5690, inner=5672, env={},
                     url="amqp://guest:guest@127.0.0.1:5690//",
                     probe="amqp", tries=240),
}
CHECKER_VERSION = "0.6"
LATE_MS = 30_000  # a job whose first START comes this long after the last fault ended counts as a late start  # bump whenever classification logic changes; report.py never pools versions
now_ms = lambda: int(time.time() * 1000)

# Network partitions go through Toxiproxy: workers -> proxy -> broker; the producer talks to the broker directly.
TOXIPROXY_IMAGE = "ghcr.io/shopify/toxiproxy:2.9.0"
TOXI_API = "http://127.0.0.1:8475"
PROXY_PORT = {"redis": 6395, "postgres": 5445, "mongo": 27445, "faktory": 7445, "rabbitmq": 5695}
NET = "queue-chaos-net"
# Process groups of every worker ever spawned. A crashed run must never leave workers behind:
# orphans keep consuming jobs from later runs on the same ports and silently corrupt results.
# Parallel instances (QC_INSTANCE=N, default 0 = the original names/ports): every port +100*N, every docker name and
# the worker pidfile get an "-iN" suffix, so N harness copies never share a container, port, proxy or worker.
INSTANCE = int(os.environ.get("QC_INSTANCE", "0"))
_OFF, SUFFIX = 100 * INSTANCE, (f"-i{INSTANCE}" if INSTANCE else "")
for _b in BACKENDS.values():
    _b["url"] = _b["url"].replace(f":{_b['port']}", f":{_b['port'] + _OFF}")
    _b["port"] += _OFF
TOXI_API = f"http://127.0.0.1:{8475 + _OFF}"
PROXY_PORT = {k: v + _OFF for k, v in PROXY_PORT.items()}
NET = "queue-chaos-net" + SUFFIX
TOXI_NAME = "queue-chaos-toxiproxy" + SUFFIX
PIDFILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), f".chaos-workers{SUFFIX}.pids")


def kill_leftover_workers():
    try:
        pids = [int(x) for x in open(PIDFILE).read().split()]
    except (OSError, ValueError):
        pids = []
    for pid in pids:
        try:
            os.killpg(pid, signal.SIGCONT); os.killpg(pid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError):
            pass
    open(PIDFILE, "w").close()
    return len(pids)


def toxi(method, path, body=None):
    import urllib.request
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(TOXI_API + path, data=data, method=method,
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=5) as resp:
        return resp.read()


def sh(*cmd, check=True):
    return subprocess.run(cmd, check=check, capture_output=True, text=True)


DISK_MB = 0   # --disk-mb: postgres data dir on a size-limited tmpfs (0 = off)
SKEW = False  # --skew: broker runs from a libfaketime image (docker/faketime/) so its clock can be shifted
FAKETIME_IMAGE = {"redis": "qc-redis-faketime:7", "postgres": "qc-postgres-faketime:16"}


def start_backend(name, proxied=False):
    """Start the broker. With proxied=True also start Toxiproxy in front of it; returns
    (container, direct_url, worker_url)."""
    b = BACKENDS[name]
    cname = f"queue-chaos-{name}{SUFFIX}"
    sh("docker", "rm", "-f", cname, TOXI_NAME, check=False)
    envs = sum([["-e", f"{k}={v}"] for k, v in b["env"].items()], [])
    net = []
    if proxied:
        sh("docker", "network", "rm", NET, check=False)
        sh("docker", "network", "create", NET)
        net = ["--network", NET]
    disk = ["--tmpfs", f"/var/lib/postgresql/data:rw,size={DISK_MB}m"] if (DISK_MB > 0 and name == "postgres") else []
    image = b["image"]
    if SKEW:
        if name not in FAKETIME_IMAGE:
            raise SystemExit("--skew supports only redis and postgres")
        image = FAKETIME_IMAGE[name]
    sh("docker", "run", "-d", "--name", cname, *net, *disk, "-p", f"{b['port']}:{b['inner']}", *envs, image)
    if SKEW:  # file did not exist at process start; libfaketime re-reads it on every call (FAKETIME_NO_CACHE=1)
        sh("docker", "exec", "-u", "0", cname, "sh", "-c", "echo '+0' > /qc/faketime")
    probe = b.get("probe", ["redis-cli", "ping"] if name == "redis" else ["pg_isready", "-U", "postgres"])

    def ready():
        if probe == "amqp":
            # AMQP protocol header; a booted broker answers with connection.start. (Running rabbitmq-diagnostics
            # in the container while it boots can crash it, so no docker exec here.)
            try:
                with socket.create_connection(("127.0.0.1", b["port"]), timeout=2) as c:
                    c.sendall(b"AMQP\x00\x00\x09\x01")
                    return c.recv(1) == b"\x01"
            except OSError:
                return False
        if probe is None:  # host TCP connect
            try:
                socket.create_connection(("127.0.0.1", b["port"]), timeout=1).close()
                return True
            except OSError:
                return False
        return sh("docker", "exec", cname, *probe, check=False).returncode == 0
    for _ in range(b.get("tries", 60)):
        if ready():
            time.sleep(1 if name == "redis" else 2)
            if not proxied:
                return cname, b["url"], b["url"]
            pp = PROXY_PORT[name]
            sh("docker", "run", "-d", "--name", TOXI_NAME, "--network", NET,
               "-p", f"{8475 + _OFF}:8474", "-p", f"{pp}:{pp}", TOXIPROXY_IMAGE)
            for _ in range(40):
                try:
                    toxi("POST", "/proxies", {"name": "broker", "listen": f"0.0.0.0:{pp}",
                                              "upstream": f"{cname}:{b['inner']}"})
                    break
                except Exception:
                    time.sleep(0.5)
            else:
                sys.exit("toxiproxy did not become ready")
            return cname, b["url"], b["url"].replace(f":{b['port']}", f":{pp}")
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
    def __init__(self, a, url, producer_url=None):
        self.a, self.url = a, url
        self.events, self.lock = [], threading.Lock()
        self.broker_lock = threading.Lock()   # producer never enqueues during a broker restart
        self.enqueued = a.jobs
        self.producing = False
        self.faults_injected = 0
        self.all_pids = []
        self.paused = set()
        self.phase_wait, self.phase_hit = None, None   # --phase: armed trigger and the slot it hit
        self.procs = {}          # slot -> (wid, Popen)
        self.exits = []          # (wid, returncode, ms, stderr tail) for workers that exited on their own
        self.incarnation = defaultdict(int)
        self.env = dict(os.environ, CHAOS_BACKEND=a.backend, CHAOS_URL=url,
                        CHAOS_STUCK_MS=str(a.stuck_ms), CHAOS_CONCURRENCY=str(a.concurrency),
                        CHAOS_GRACE_MS=str(int(a.grace_s * 1000)))
        # the producer bypasses the proxy, so partitions only cut off consumers
        self.penv = dict(self.env, CHAOS_URL=producer_url or url)
        self.partitioned = False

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
        self.all_pids.append(p.pid)
        with open(PIDFILE, "a") as f:
            f.write(f"{p.pid}\n")
        threading.Thread(target=self.read, args=(p,), daemon=True).start()

    def kill_all(self):
        """Kill every worker this run ever spawned (idempotent; also used on crash)."""
        for pid in self.all_pids:
            try:
                os.killpg(pid, signal.SIGCONT); os.killpg(pid, signal.SIGKILL)
            except (ProcessLookupError, PermissionError):
                pass
        if not getattr(self, "end_ms", None):
            self.end_ms = now_ms()
        open(PIDFILE, "w").close()

    def read(self, p):
        for line in p.stdout:
            parts = line.split()
            if len(parts) == 4 and parts[0] in ("START", "END", "CANCEL"):
                self.log(parts[0], int(parts[1]), parts[2], int(parts[3]))
                if self.phase_wait is not None and parts[0] == self.a.phase.upper():
                    self.phase_trigger(parts[2])

    def phase_trigger(self, wid):
        # --phase: the first matching START/END from a running, unpaused worker fires the armed fault on it
        with self.lock:
            ev = self.phase_wait
            if ev is None or ev.is_set():
                return
            for slot, (w, _) in self.procs.items():
                if w == wid and slot not in self.paused:
                    self.phase_hit = slot
                    ev.set()
                    return

    def wait_phase(self):
        """Arm a phase trigger and wait for it; returns the worker slot that hit it, or None on timeout."""
        ev = threading.Event()
        with self.lock:
            self.phase_wait, self.phase_hit = ev, None
        ev.wait(self.a.phase_timeout_s)
        with self.lock:
            hit, self.phase_wait = self.phase_hit, None
        if hit is None:
            self.log("PHASE_TIMEOUT", -1, "-", now_ms())
            return None
        if self.a.phase_delay_ms:
            time.sleep(self.a.phase_delay_ms / 1000)
        return hit

    def inject(self, cname):
        free = [i for i in range(self.a.workers) if i not in self.paused] or list(range(self.a.workers))
        slot = random.choice(free)
        wid, p = self.procs[slot]
        f = self.a.fault
        if f == "mix":
            # harsh mode: every injection draws a fault type (seeded); faults overlap in time (pause and
            # partition are timed, so a kill/term/restart can land while they are active). Never two
            # partitions at once (overlapping toxics conflict).
            kinds = [k for k in self.a.mix.split(",") if not (k == "partition" and self.partitioned)]
            f = random.choice(kinds)
        if self.a.phase and f in ("kill", "term", "pause"):
            hit = self.wait_phase()
            if hit is not None:
                slot = hit
                wid, p = self.procs[slot]
                self.log("PHASE_HIT", -1, wid, now_ms())
        if f == "kill":
            sig(p, signal.SIGKILL); p.wait()
            self.log("KILL", -1, wid, now_ms())
            self.spawn(slot)
        elif f == "term":
            # graceful shutdown (deploy/scale-down): SIGTERM, the adapter runs the queue's own
            # shutdown with a CHAOS_GRACE_MS budget; in-flight jobs still running when it expires
            # are cancelled (their futures dropped / tasks aborted). Harness backstop: SIGKILL.
            if self.a.term_scope == "main":
                # only the process we started (docker stop / Kubernetes style); its children are
                # left to the queue's own shutdown. Default "group" = systemd KillMode=control-group.
                try: os.kill(p.pid, signal.SIGTERM)
                except (ProcessLookupError, PermissionError, AttributeError, TypeError): pass
            else:
                sig(p, signal.SIGTERM)
            self.log("TERM", -1, wid, now_ms())
            try:
                p.wait(timeout=self.a.grace_s + 3.0)
            except subprocess.TimeoutExpired:
                sig(p, signal.SIGKILL); p.wait()
                self.log("KILL", -1, wid, now_ms())
            self.log("EXIT", -1, wid, now_ms())
            self.spawn(slot)
        elif f == "pause":
            # non-blocking: other faults and the producer keep going while this worker is frozen
            sig(p, signal.SIGSTOP)
            self.log("PAUSE", -1, wid, now_ms())
            self.paused.add(slot)

            def resume(p=p, wid=wid, slot=slot):
                sig(p, signal.SIGCONT)
                self.log("RESUME", -1, wid, now_ms())
                self.paused.discard(slot)
            threading.Timer(self.a.pause_s, resume).start()
        elif f == "partition":
            # black-hole traffic both ways (connections hang, no RST), heal after --partition-s
            for stream in ("upstream", "downstream"):
                toxi("POST", "/proxies/broker/toxics", {"name": f"cut_{stream}", "type": "timeout",
                                                        "stream": stream, "attributes": {"timeout": 0}})
            self.partitioned = True
            self.log("PARTITION_START", -1, "-", now_ms())

            def heal():
                for stream in ("upstream", "downstream"):
                    try:
                        toxi("DELETE", f"/proxies/broker/toxics/cut_{stream}")
                    except Exception:
                        pass
                self.log("PARTITION_END", -1, "-", now_ms())
                self.partitioned = False
            threading.Timer(self.a.partition_s, heal).start()
        elif f == "broker-restart":
            with self.broker_lock:
                self.log("BROKER_DOWN", -1, "-", now_ms())
                sh("docker", "restart", cname)
                self.log("BROKER_UP", -1, "-", now_ms())
        elif f in ("clockskew", "clockjump"):
            if not SKEW:
                raise RuntimeError("clockskew/clockjump need --skew")
            def setclock(v):
                sh("docker", "exec", "-u", "0", cname, "sh", "-c", f"echo '{v}' > /qc/faketime")
            offs = [int(x) for x in self.a.skew_s.split(",")]
            if f == "clockskew":
                off = random.choice(offs)
                setclock(f"{off:+d}")
                self.log("CLOCK_SKEW", off, "-", now_ms())
                time.sleep(self.a.skew_hold_s)
                setclock("+0")
                self.log("CLOCK_RESET", -1, "-", now_ms())
            else:
                off = abs(random.choice(offs))
                setclock(f"{off:+d}")
                self.log("CLOCK_JUMP", off, "-", now_ms())
        elif f == "diskfull":
            if not (DISK_MB > 0 and self.a.backend == "postgres"):
                raise RuntimeError("diskfull needs --backend postgres and --disk-mb > 0")
            pgd = "/var/lib/postgresql/data"
            margin = int(self.a.disk_margin_mb * 1024 * 1024)
            fill = (f"free=$(df -P -B1 {pgd} | awk 'NR==2{{print $4}}'); n=$((free-{margin})); "
                    f"[ $n -gt 0 ] || exit 0; "
                    f"fallocate -l $n {pgd}/qc_fill || dd if=/dev/zero of={pgd}/qc_fill bs=1M count=$((n/1048576)) 2>/dev/null; true")
            sh("docker", "exec", cname, "sh", "-c", fill, check=False)
            self.log("DISK_FULL", -1, "-", now_ms())
            time.sleep(self.a.diskfull_s)
            sh("docker", "exec", cname, "rm", "-f", f"{pgd}/qc_fill", check=False)
            self.log("DISK_FREE", -1, "-", now_ms())
            # Postgres may have crashed/restarted on WAL ENOSPC; wait until it accepts connections again
            ok = False
            for _ in range(120):
                if sh("docker", "exec", cname, "pg_isready", "-U", "postgres", check=False).returncode == 0:
                    ok = True; break
                time.sleep(0.5)
            if not ok:
                print("diskfull: postgres not ready 60s after DISK_FREE", file=sys.stderr)
            else:
                st = sh("docker", "inspect", "-f", "{{.RestartCount}} {{.State.StartedAt}}", cname, check=False).stdout.strip()
                print(f"diskfull: postgres ready again ({st})", file=sys.stderr)
        self.faults_injected += 1

    def safe_inject(self, cname):
        """A fault that fails to inject is logged, not allowed to crash the run."""
        try:
            self.inject(cname)
        except Exception as e:  # noqa: BLE001 - record and keep the run going
            self.log("FAULT_ERROR", -1, "-", now_ms())
            print(f"fault injection failed: {e!r}", file=sys.stderr)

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
        if self.producing:
            return False
        with self.lock:
            return len({e[1] for e in self.events if e[0] == "END"}) >= self.enqueued

    def produce(self, enq):
        """Steady arrivals: `rate` jobs per second for the whole fault window."""
        a, nid = self.a, 0
        per = max(1, int(a.rate))
        t_end = time.time() + a.fault_window
        while time.time() < t_end:
            t = time.time()
            with self.broker_lock:
                # --long-every with --rate: the last job of every max(1, long_every // rate)-th batch is long
                if a.long_every and (nid // per) % max(1, a.long_every // per) == 0:
                    if per > 1:
                        enq(nid, nid + per - 1, a.work_ms)
                    enq(nid + per - 1, nid + per, a.long_ms)
                else:
                    enq(nid, nid + per, a.work_ms)
            nid += per
            self.enqueued = nid
            time.sleep(max(0.0, 1.0 - (time.time() - t)))
        self.producing = False

    def fault_times(self, t0):
        """Exactly --faults faults, one at a jittered point inside each equal slot of the window."""
        n, w = self.a.faults, self.a.fault_window
        return [t0 + (i + random.uniform(0.2, 0.8)) * w / n for i in range(n)]

    def go(self, cname):
        a = self.a
        n_long = a.jobs // a.long_every if a.long_every else 0
        split = a.jobs - n_long
        def enq(*x):
            # A real producer retries a failed enqueue (e.g. disk full). The failed call may have inserted part of
            # its range, so the retry can create a second copy of those ids: logged as ENQ_RETRY lo hi so the
            # checker treats duplicates of those ids as explained. Without failures this is the old behaviour.
            for attempt in range(120):
                try:
                    return subprocess.run([a.adapter, "enqueue", *map(str, x)], env=self.penv, check=True,
                                          stdout=subprocess.DEVNULL)
                except subprocess.CalledProcessError:
                    self.log("ENQ_RETRY", x[0], str(x[1]), now_ms())
                    time.sleep(1)
            raise RuntimeError(f"enqueue {x} failed 120 times")
        if a.rate:
            self.enqueued, self.producing = 0, True
        else:
            enq(0, split, a.work_ms)
            if n_long:  # long jobs (longer than the stuck timeout) take the last ids
                enq(split, a.jobs, a.long_ms)
        for s in range(a.workers):
            self.spawn(s)
        t0 = time.time()
        if a.rate:
            threading.Thread(target=self.produce, args=(enq,), daemon=True).start()
        planned = self.fault_times(t0) if a.faults else []
        next_fault = t0 + a.fault_every
        while time.time() - t0 < a.fault_window + a.drain:
            self.check_exits()
            if self.done() and not planned and not self.paused and not self.partitioned:
                break
            now = time.time()
            if a.fault not in ("none", "cmdhold"):
                if planned:
                    # never start a partition while the previous one is still active (overlapping
                    # toxics conflict); it starts as soon as the network heals
                    if now >= planned[0] and not (a.fault == "partition" and self.partitioned):
                        planned.pop(0)
                        self.safe_inject(cname)
                elif not a.faults and now < t0 + a.fault_window and now >= next_fault:
                    self.safe_inject(cname)
                    # jitter (seeded) so different seeds hit different execution points
                    next_fault = time.time() + a.fault_every * random.uniform(0.5, 1.5)
            time.sleep(0.1)
        time.sleep(1.0)  # let in-flight END lines arrive
        for _, p in self.procs.values():
            sig(p, signal.SIGCONT); sig(p, signal.SIGKILL)
        self.end_ms = now_ms()


def recovery_summary(res):
    rec = sorted(res.get("recovery_ms", []))
    out = f" recov_p50_ms={rec[len(rec) // 2]} recov_max_ms={rec[-1]}" if rec else ""
    late = res.get("late_start", [])
    if late:
        out += f" late_starts={len(late)} late_max_s={max(d for _, d in late) / 1000:.0f}"
    return out


def leftover_keys(broker_state, n=4):
    """Non-empty queue-looking keys/tables left in the broker (where lost jobs may be stranded)."""
    skip = ("binding", "pidbox", "heartbeat", "stat", "schema", "migration", "lock", "finished", "complete",
            "succeeded", "result", "processed", "worker")
    perjob = re.compile(r"[0-9a-f]{16,}|[0-9a-f]{8}-[0-9a-f]{4}-")   # per-job keys (ids, uuids) are noise here
    rows = []
    for line in broker_state:
        parts = line.split("\t")
        if (len(parts) >= 2 and parts[-1].isdigit() and int(parts[-1]) > 0
                and not any(k in parts[0].lower() for k in skip) and not perjob.search(parts[0])):
            rows.append((int(parts[-1]), parts[0]))
    return [f"{k}={c}" for c, k in sorted(rows, reverse=True)[:n]]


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
        # which commands the server actually executed (e.g. to confirm a client code path)
        stats = sh("docker", "exec", cname, "redis-cli", "INFO", "commandstats", check=False).stdout
        out += [l.strip() for l in stats.splitlines()
                if l.startswith(("cmdstat_brpop", "cmdstat_blpop", "cmdstat_evalsha", "cmdstat_eval:",
                                 "cmdstat_lpop", "cmdstat_rpop", "cmdstat_zadd", "cmdstat_hset"))]
    elif backend == "postgres":
        q = ("SELECT relname, n_live_tup FROM pg_stat_user_tables ORDER BY relname")
        res = sh("docker", "exec", cname, "psql", "-U", "postgres", "-d", "chaos", "-At", "-F", "\t", "-c", q, check=False)
        out = res.stdout.strip().splitlines()
        st = sh("docker", "exec", cname, "psql", "-U", "postgres", "-d", "chaos", "-At", "-F", "\t", "-c",
                "SELECT 'status:' || status, count(*) FROM asyncq_jobs GROUP BY status", check=False)
        out += st.stdout.strip().splitlines()  # asyncq-only; harmless for other queues
        gj = sh("docker", "exec", cname, "psql", "-U", "postgres", "-d", "chaos", "-At", "-F", "\t", "-c",
                "SELECT 'good_jobs_unfinished', count(*) FILTER (WHERE finished_at IS NULL), "
                "'claimed', count(*) FILTER (WHERE finished_at IS NULL AND locked_by_id IS NOT NULL) FROM good_jobs",
                check=False)
        out += gj.stdout.strip().splitlines()  # good_job-only; harmless for other queues
    return out


def analyze(events, jobs, end_ms, stuck_ms, contract="at-least-once"):
    # a worker that was killed OR exited on its own stops executing at that moment
    killed = {e[2]: e[3] for e in events if e[0] in ("KILL", "EXIT")}
    pauses = defaultdict(list)   # wid -> [(pause_ts, resume_ts)]
    for kind, _, wid, ts in sorted(events, key=lambda e: e[3]):
        if kind == "PAUSE": pauses[wid].append([ts, end_ms])
        elif kind == "RESUME" and pauses[wid]: pauses[wid][-1][1] = ts
    # a network partition cuts every worker off from the broker: for lease purposes it acts like a
    # pause of all workers (they keep running jobs they can no longer renew)
    partitions = []
    for kind, _, _, ts in sorted(events, key=lambda e: e[3]):
        if kind == "PARTITION_START": partitions.append([ts, end_ms])
        elif kind == "PARTITION_END" and partitions: partitions[-1][1] = ts

    def wpauses(wid):
        return pauses[wid] + partitions

    def paused_past_lease(x, other_start):
        # x's worker froze for longer than the lease either
        #  - after x started and before the other execution began (lease expired mid-run), or
        #  - shortly before x started (it claimed the job, froze, then ran a stale claim)
        return any(p1 - p0 > stuck_ms and
                   ((x[1] <= p0 <= other_start) or (x[1] - stuck_ms <= p1 <= x[1]))
                   for p0, p1 in wpauses(x[0]))
    execs = defaultdict(list)    # job -> [[wid, start, end]]
    for kind, job, wid, ts in sorted(events, key=lambda e: e[3]):
        if kind == "START":
            execs[job].append([wid, ts, None, None])
        elif kind == "CANCEL":   # handler stopped without finishing: ends the interval, not a completion
            for x in reversed(execs[job]):
                if x[0] == wid and x[2] is None and x[3] is None:
                    x[3] = ts; break
        elif kind == "END":
            for x in reversed(execs[job]):
                if x[0] == wid and x[2] is None:
                    x[2] = ts; break
    res = dict(jobs=jobs, completed_once=0, lost=[], dup_complete=[], dup_unexplained=[], concurrent=[], lease_overlap=[], redelivered=[],
               recovery_ms=[], late_start=[], lost_by_contract=[])
    broker = [e[3] for e in events if e[0] in ("BROKER_DOWN", "BROKER_UP", "PARTITION_START", "PARTITION_END", "DISK_FULL", "DISK_FREE", "CLOCK_SKEW", "CLOCK_RESET", "CLOCK_JUMP")]
    worker_faults = defaultdict(list)   # wid -> [ts] of KILL/EXIT/PAUSE
    for e in events:
        if e[0] in ("KILL", "EXIT", "PAUSE"):
            worker_faults[e[2]].append(e[3])

    def explained(first, second):
        # first/second = [wid, start, end]. A duplicate is explained when
        #  - the first worker was hit (kill/exit/pause) or the broker restarted between the
        #    first START and the second START (the ack may have been lost), or
        #  - the second worker was frozen during the lease window before it started (it ran a
        #    stale claim after the job was reaped and completed elsewhere)
        lo, hi = first[1], second[1]
        if any(lo <= t <= hi for t in worker_faults[first[0]]) or any(lo <= t <= hi for t in broker):
            return True
        if any(p0 <= hi and p1 >= lo - stuck_ms for p0, p1 in wpauses(second[0])):
            return True
        # either execution ran a stale claim: its worker froze past the lease just before it started
        return any(p1 - p0 > stuck_ms and x[1] - stuck_ms <= p1 <= x[1]
                   for x in (first, second) for p0, p1 in wpauses(x[0]))
    retried = set()   # ids whose enqueue was retried after a failure: a second copy is explained
    for e in events:
        if e[0] == "ENQ_RETRY": retried.update(range(int(e[1]), int(e[2])))
    for j in range(jobs):
        xs = execs.get(j, [])
        ends = sum(1 for x in xs if x[2] is not None)
        if ends == 0: res["lost"].append(j)
        elif ends == 1: res["completed_once"] += 1
        else:
            res["dup_complete"].append(j)
            done = sorted((x for x in xs if x[2] is not None), key=lambda x: x[1])
            if j not in retried and not all(explained(done[i], done[i + 1]) for i in range(len(done) - 1)):
                res["dup_unexplained"].append(j)
        if any(x[2] is None and x[0] in killed for x in xs) and len(xs) > 1:
            res["redelivered"].append(j)
        # interval of an execution: until END or CANCEL, else until its worker was killed, else run end
        iv = [(x[1], x[2] or x[3] or killed.get(x[0], end_ms)) for x in xs]
        pairs = [(i, k) for i in range(len(iv)) for k in range(i + 1, len(iv))
                 if iv[i][0] < iv[k][1] and iv[k][0] < iv[i][1]]
        bug = [(i, k) for i, k in pairs
               if not (paused_past_lease(xs[i], xs[k][1]) or paused_past_lease(xs[k], xs[i][1]))]
        if bug and j not in retried: res["concurrent"].append(j)
        elif pairs: res["lease_overlap"].append(j)
        # recovery time: worker of an unfinished run died -> next START of the same job
        for a_, b_ in zip(xs, xs[1:]):
            if a_[2] is None and a_[0] in killed and b_[1] >= killed[a_[0]]:
                res["recovery_ms"].append(b_[1] - killed[a_[0]])
    # Documented at-most-once contract: a job that STARTed on a worker that was then killed or exited, and never
    # completed, is lost as the library documents ("lost_by_contract"). Jobs that never started stay "lost".
    if contract == "at-most-once":
        deaths = defaultdict(list)
        for e in events:
            if e[0] in ("KILL", "EXIT"):
                deaths[e[2]].append(e[3])
        keep = []
        for j in res["lost"]:
            xs = execs.get(j, [])
            if xs and any(t >= xs[-1][1] for t in deaths[xs[-1][0]]):
                res["lost_by_contract"].append(j)
            else:
                keep.append(j)
        res["lost"] = keep
    # late starts: first START more than LATE_MS after the last fault ended (stranded, then recovered late)
    marks = [e[3] for e in events if e[0] in ("KILL", "TERM", "PAUSE", "RESUME", "BROKER_UP", "PARTITION_END",
                                              "DISK_FREE", "CLOCK_RESET", "CLOCK_JUMP")]
    if marks:
        last = max(marks)
        for j in range(jobs):
            xs = execs.get(j, [])
            if xs and xs[0][1] - last > LATE_MS:
                res["late_start"].append([j, xs[0][1] - last])
    return res


def main():
    if len(sys.argv) > 1 and sys.argv[1] == "check":
        import qcheck
        return qcheck.main(sys.argv[2:])
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--adapter", required=True, help="path to adapter binary")
    ap.add_argument("--contract", choices=["at-least-once", "at-most-once"], default="at-least-once",
                    help="the queue's documented delivery guarantee. at-most-once: jobs that started on a worker that "
                         "was then killed or exited are reported as lost_by_contract, not lost (see docs/contracts.json)")
    ap.add_argument("--backend", choices=BACKENDS, default="redis")
    ap.add_argument("--fault", choices=["none", "kill", "term", "pause", "broker-restart", "partition", "diskfull", "clockskew", "clockjump", "mix", "cmdhold"], default="none")
    ap.add_argument("--hold", action="append", default=[], help="cmdhold rule CMD[:ARGPAT]:ms[:prob] (repeatable); see tools/resp_hold.py")
    ap.add_argument("--phase", choices=["", "start", "end"], default="",
                    help="kill/term/pause fire on the worker that just printed the next START (mid-job) or END "
                         "(handler done, ack/finalize not yet written) instead of a random worker")
    ap.add_argument("--phase-delay-ms", type=int, default=0, help="--phase: wait this long after the event before the fault")
    ap.add_argument("--phase-timeout-s", type=float, default=5.0, help="--phase: fall back to a random worker after this")
    ap.add_argument("--discover", action="store_true", help="cmdhold: log per-connection command histogram to <out>/discover-seedN.tsv")
    ap.add_argument("--mix", default="kill,term,pause,broker-restart,partition",
                    help="mix fault: comma-separated fault types to draw from (seeded)")
    ap.add_argument("--disk-mb", type=int, default=0,
                    help="postgres only: data dir on a tmpfs of this many MB (0 = off); needed for --fault diskfull")
    ap.add_argument("--diskfull-s", type=float, default=5.0, help="how long the disk stays full")
    ap.add_argument("--disk-margin-mb", type=float, default=float(os.environ.get("QC_DISK_MARGIN_MB", 0)),
                    help="free space left when filling, so rm still works")
    ap.add_argument("--skew", action="store_true", help="start redis/postgres from the libfaketime image (docker/faketime/)")
    ap.add_argument("--skew-s", default="30,-30,120", help="clockskew/clockjump offsets in seconds, comma list")
    ap.add_argument("--skew-hold-s", type=float, default=10.0, help="how long clockskew holds the offset")
    ap.add_argument("--jobs", type=int, default=200)
    ap.add_argument("--work-ms", type=int, default=300)
    ap.add_argument("--long-every", type=int, default=0, help="every Nth job is long (0 = none)")
    ap.add_argument("--long-ms", type=int, default=6000)
    ap.add_argument("--workers", type=int, default=3)
    ap.add_argument("--concurrency", type=int, default=4)
    ap.add_argument("--stuck-ms", type=int, default=2000, help="queue's stuck/visibility timeout")
    ap.add_argument("--fault-every", type=float, default=3.0)
    ap.add_argument("--pause-s", type=float, default=5.0)
    ap.add_argument("--partition-s", type=float, default=5.0, help="duration of each network partition")
    ap.add_argument("--term-scope", choices=["group", "main"], default="group",
                    help="term fault: SIGTERM the worker's process group (default) or only its main process")
    ap.add_argument("--grace-s", type=float, default=1.0,
                    help="term fault: graceful-shutdown budget passed to the adapter (CHAOS_GRACE_MS)")
    ap.add_argument("--fault-window", type=float, default=20.0)
    ap.add_argument("--drain", type=float, default=40.0)
    ap.add_argument("--rate", type=float, default=0,
                    help="steady arrivals: jobs/s for the whole fault window (0 = enqueue --jobs up front)")
    ap.add_argument("--faults", type=int, default=0,
                    help="inject exactly N faults, one per equal slot of the window (0 = every --fault-every s)")
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--supervise", action="store_true",
                    help="restart workers that exit on their own (like systemd/k8s would)")
    ap.add_argument("--out", default="results")
    a = ap.parse_args()
    random.seed(a.seed)
    global DISK_MB, SKEW
    SKEW = a.skew
    DISK_MB = a.disk_mb
    left = kill_leftover_workers()
    if left:
        print(f"killed {left} leftover worker process group(s) from an earlier run", file=sys.stderr)
    cname, direct_url, worker_url = start_backend(a.backend, proxied=(a.fault in ("partition", "mix")))
    proxy = None
    if a.fault == "cmdhold":
        if a.backend != "redis":
            sys.exit("cmdhold supports the redis backend only")
        os.makedirs(a.out, exist_ok=True)
        hold_log = f"{a.out}/hold-seed{a.seed}-{int(time.time())}.log"
        pargs = [sys.executable, os.path.join(os.path.dirname(os.path.abspath(__file__)), "tools", "resp_hold.py"),
                 "--listen", str(PROXY_PORT["redis"]), "--upstream", f"127.0.0.1:{BACKENDS['redis']['port']}",
                 "--log", hold_log, "--seed", str(a.seed)]
        for h in a.hold:
            pargs += ["--hold", h]
        if a.discover:
            pargs += ["--discover", f"{a.out}/discover-seed{a.seed}.tsv"]
        proxy = subprocess.Popen(pargs)
        time.sleep(1.0)
        worker_url = direct_url.replace(f":{BACKENDS['redis']['port']}", f":{PROXY_PORT['redis']}")
    r = Run(a, worker_url, producer_url=direct_url)
    try:
        r.go(cname)
    finally:
        r.kill_all()
        if proxy:
            proxy.terminate(); proxy.wait()
            for line in open(hold_log):
                k, conn, cmd, key, ms, ts = line.rstrip("\n").split("\t")
                r.log("HOLD", f"{cmd} {key} {ms}ms", conn, int(ts))
        broker_state = dump_broker(a.backend, cname)
        sh("docker", "rm", "-f", cname, TOXI_NAME, check=False)
        sh("docker", "network", "rm", NET, check=False)
    res = analyze(r.events, r.enqueued, r.end_ms, a.stuck_ms, a.contract)
    os.makedirs(a.out, exist_ok=True)
    tag = f"{a.backend}-{a.fault}-seed{a.seed}-{int(time.time())}"
    with open(f"{a.out}/{tag}.events.tsv", "w") as f:
        f.writelines("\t".join(map(str, e)) + "\n" for e in sorted(r.events, key=lambda e: e[3]))
    with open(f"{a.out}/{tag}.broker.txt", "w") as f:
        f.write("\n".join(broker_state) + "\n")
    with open(f"{a.out}/{tag}.json", "w") as f:
        json.dump(dict(checker_version=CHECKER_VERSION, mode=os.environ.get("CHAOS_MODE", ""),
                       faults_injected=r.faults_injected, jobs_enqueued=r.enqueued, end_ms=r.end_ms,
                       config=vars(a), result=res, worker_exits=r.exits), f, indent=1)
    # A run where nothing was enqueued or nothing completed (e.g. workers crashed at startup) proves
    # nothing: report it as INVALID instead of letting "lost=0" look like a clean result.
    invalid = r.enqueued == 0 or res["completed_once"] + len(res["dup_complete"]) == 0
    if invalid:
        print(f"{tag}: INVALID run (enqueued={r.enqueued}, completed=0, worker_exits={len(r.exits)}) — check worker stderr")
        return 2
    print(f"{tag}: jobs={r.enqueued} faults={r.faults_injected} completed_once={res['completed_once']} lost={len(res['lost'])} "
          f"dup_complete={len(res['dup_complete'])} dup_unexplained={len(res['dup_unexplained'])} concurrent={len(res['concurrent'])} "
          f"lease_overlap={len(res['lease_overlap'])} "
          f"redelivered={len(res['redelivered'])} worker_exits={len(r.exits)}"
          + (f" lost_by_contract={len(res['lost_by_contract'])}" if a.contract == "at-most-once" else "")
          + recovery_summary(res))
    if res["lost"]:
        left = leftover_keys(broker_state)
        if left:
            print("  broker still holds: " + " ".join(left))
    for wid, rc, _, tail in r.exits[:2]:
        print(f"  exit {wid} rc={rc}: {tail.splitlines()[-1] if tail else ''}")
    return 1 if res["lost"] or res["concurrent"] else 0


if __name__ == "__main__":
    sys.exit(main())
