#!/usr/bin/env python3
"""Redis RESP proxy that holds selected commands before forwarding them (asyncio, stdlib only).

Per client connection it parses RESP command arrays. A command matching a --hold rule is delayed H ms before it
is forwarded (that connection's later pipelined commands wait behind it, other connections are unaffected).

  --hold 'CMD[:ARGPAT]:ms[:prob]'   CMD = command name or * ; ARGPAT = fnmatch on any argument (a plain word is a
                                    substring match). ARGPAT cannot contain ':' (use '*' or '?' instead).
                                    EVALSHA also matches a tag derived from the script body once seen
                                    (EVAL / SCRIPT LOAD), e.g. 'EVALSHA:*extendLock*:3000'.
  examples: EVALSHA:3000:0.2   ZADD:*retry*:2000   LMOVE:1500
  --log FILE           append 'HOLD<TAB>conn<TAB>cmd<TAB>key<TAB>ms<TAB>ts_ms' for every held command
  --discover FILE      per-connection histogram of (command, first key), rewritten every 3 s and at exit
"""
import argparse, asyncio, fnmatch, hashlib, random, re, signal, time
from collections import defaultdict


def now_ms(): return int(time.time() * 1000)


def parse_rule(s):
    p = s.split(":")
    cmd, pat, rest = p[0].upper(), None, p[1:]
    if rest and not re.fullmatch(r"\d+(\.\d+)?", rest[0]):
        pat, rest = rest[0], rest[1:]
    if not rest:
        raise SystemExit(f"bad --hold rule {s!r}")
    return dict(cmd=cmd, pat=pat, ms=float(rest[0]), prob=float(rest[1]) if len(rest) > 1 else 1.0, raw=s)


def pat_match(pat, args):
    wild = any(c in pat for c in "*?[")
    for a in args:
        if wild:
            if fnmatch.fnmatchcase(a, pat): return True
        elif pat in a: return True
    return False


def parse_cmds(buf):
    """Return ([(args, raw_bytes)], leftover) for each complete command in buf."""
    out, i = [], 0
    while i < len(buf):
        j = buf.find(b"\r\n", i)
        if j < 0: break
        if buf[i:i + 1] != b"*":      # inline command
            out.append(([x.decode("latin1") for x in buf[i:j].split()], buf[i:j + 2])); i = j + 2; continue
        n, k, args, ok = int(buf[i + 1:j]), j + 2, [], True
        for _ in range(n):
            e = buf.find(b"\r\n", k)
            if e < 0: ok = False; break
            ln = int(buf[k + 1:e])
            if len(buf) < e + 2 + ln + 2: ok = False; break
            args.append(buf[e + 2:e + 2 + ln].decode("latin1")); k = e + 2 + ln + 2
        if not ok: break
        out.append((args, buf[i:k])); i = k
    return out, buf[i:]


class Proxy:
    def __init__(self, a):
        self.a, self.rules = a, [parse_rule(r) for r in a.hold]
        self.nconn, self.hist, self.names, self.script_tag = 0, defaultdict(int), {}, {}
        self.logf = open(a.log, "a", buffering=1) if a.log else None

    def tag_script(self, body):
        t = re.sub(r"\s+", " ", re.sub(r"--\[\[|\]\]|--", " ", body[:400])).strip()[:70]
        self.script_tag[hashlib.sha1(body.encode("latin1")).hexdigest()] = t

    def key_of(self, cmd, args):
        if cmd in ("EVAL", "EVALSHA") and len(args) > 2:
            nk = int(args[2]) if args[2].isdigit() else 0
            tag = self.script_tag.get(args[1].lower(), args[1][:8]) if cmd == "EVALSHA" else args[1][:40]
            return f"[{tag}] " + (args[3] if nk and len(args) > 3 else "-")
        return args[1] if len(args) > 1 else "-"

    async def handle(self, cr, cw):
        self.nconn += 1
        cid = f"c{self.nconn}"
        try:
            ur, uw = await asyncio.open_connection(self.a.upstream_host, self.a.upstream_port)
        except OSError:
            cw.close(); return

        async def down():
            try:
                while d := await ur.read(65536):
                    cw.write(d); await cw.drain()
            except Exception: pass
            cw.close()

        asyncio.create_task(down())
        buf = b""
        try:
            while d := await cr.read(65536):
                buf += d
                cmds, buf = parse_cmds(buf)
                for args, raw in cmds:
                    if args: await self.on_cmd(cid, args)
                    uw.write(raw); await uw.drain()
        except Exception: pass
        uw.close(); cw.close()

    async def on_cmd(self, cid, args):
        cmd = args[0].upper()
        if cmd == "EVAL" and len(args) > 1: self.tag_script(args[1])
        if cmd == "SCRIPT" and len(args) > 2 and args[1].upper() == "LOAD": self.tag_script(args[2])
        if cmd == "CLIENT" and len(args) > 2 and args[1].upper() == "SETNAME": self.names[cid] = args[2]
        key = self.key_of(cmd, args)
        if self.a.discover:
            self.hist[(cid, cmd, re.sub(r"\d+", "#", key)[:90])] += 1
        tag = [self.script_tag.get(args[1].lower(), "")] if cmd == "EVALSHA" and len(args) > 1 else []
        for r in self.rules:
            if r["cmd"] not in ("*", cmd): continue
            if r["pat"] and not pat_match(r["pat"], args[1:] + tag): continue
            if r["prob"] < 1 and random.random() >= r["prob"]: continue
            if self.logf:
                self.logf.write(f"HOLD\t{cid}\t{cmd}\t{key[:120].replace(chr(9), ' ')}\t{int(r['ms'])}\t{now_ms()}\n")
            await asyncio.sleep(r["ms"] / 1000)
            return

    def dump(self):
        if not self.a.discover: return
        with open(self.a.discover, "w") as f:
            for (cid, cmd, k), n in sorted(self.hist.items(), key=lambda x: (x[0][0], -x[1])):
                f.write(f"{cid}\t{self.names.get(cid, '-')}\t{cmd}\t{k}\t{n}\n")


async def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--listen", type=int, required=True)
    ap.add_argument("--upstream", required=True, help="host:port")
    ap.add_argument("--hold", action="append", default=[])
    ap.add_argument("--log")
    ap.add_argument("--discover")
    ap.add_argument("--seed", type=int, default=1)
    a = ap.parse_args()
    random.seed(a.seed)
    a.upstream_host, port = a.upstream.rsplit(":", 1)
    a.upstream_port = int(port)
    p = Proxy(a)
    srv = await asyncio.start_server(p.handle, "127.0.0.1", a.listen, backlog=512)
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for s in (signal.SIGTERM, signal.SIGINT): loop.add_signal_handler(s, stop.set)

    async def dumper():
        while True:
            await asyncio.sleep(3); p.dump()
    asyncio.create_task(dumper())
    await stop.wait()
    p.dump(); srv.close()


if __name__ == "__main__":
    asyncio.run(main())
