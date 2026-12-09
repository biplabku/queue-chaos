"""Lost-fetch-reply A/B for dramatiq RedisBroker (Bogdanp/dramatiq#925).

A TCP proxy in front of Redis forwards every command. When the client sends the
dispatch script with the "fetch" command, the proxy arms; it drops the next reply
from Redis (the script has already run) and closes both sockets, every Nth fetch.
Then: did every message run exactly once, and is this broker's ack set empty?
Usage: python run.py <messages> <drop_every_nth_fetch> [delay_ms]
With delay_ms, every message is enqueued with that delay, so it goes through the delay queue.
"""
import socket, sys, threading, time, collections
import dramatiq, redis
from dramatiq.brokers.redis import RedisBroker
from dramatiq import Worker
import dramatiq.worker as dw

N, EVERY = int(sys.argv[1]), int(sys.argv[2])
DELAY = int(sys.argv[3]) if len(sys.argv) > 3 else None
REDIS, PROXY = ("127.0.0.1", 6379), ("127.0.0.1", 6380)
stats = collections.Counter()

def pipe(cli):
    up = socket.create_connection(REDIS)
    armed = [False]
    def c2s():
        try:
            while (b := cli.recv(65536)):
                if b"fetch" in b and (b"EVALSHA" in b.upper() or b"EVAL" in b.upper()):
                    stats["fetches"] += 1
                    if stats["fetches"] % EVERY == 0:
                        armed[0] = True
                up.sendall(b)
        except OSError: pass
        finally:
            for s in (up, cli):
                try: s.close()
                except OSError: pass
    def s2c():
        try:
            while (b := up.recv(65536)):
                if armed[0]:
                    stats["drops"] += 1
                    break
                cli.sendall(b)
        except OSError: pass
        finally:
            for s in (up, cli):
                try: s.shutdown(socket.SHUT_RDWR); s.close()
                except OSError: pass
    threading.Thread(target=c2s, daemon=True).start()
    threading.Thread(target=s2c, daemon=True).start()

def serve():
    srv = socket.socket(); srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv.bind(PROXY); srv.listen(64)
    while True:
        cli, _ = srv.accept(); pipe(cli)

threading.Thread(target=serve, daemon=True).start()
redis.Redis(*REDIS).flushall()
broker = RedisBroker(host=PROXY[0], port=PROXY[1])
dramatiq.set_broker(broker)
dw.CONSUMER_RESTART_DELAY_SECS = 0.2
runs = collections.Counter()

@dramatiq.actor(max_retries=0)
def work(n):
    time.sleep(0.02); runs[n] += 1

direct = RedisBroker(host=REDIS[0], port=REDIS[1])
for n in range(N):
    direct.enqueue(work.message(n).copy(queue_name="default"), delay=DELAY)
w = Worker(broker, worker_threads=4); w.start()
deadline = time.time() + 90
while time.time() < deadline and sum(runs.values()) < N:
    time.sleep(0.5)
time.sleep(3)
w.stop()
r = redis.Redis(*REDIS)
acks = r.smembers(f"dramatiq:__acks__.{broker.broker_id}.default") | r.smembers(f"dramatiq:__acks__.{broker.broker_id}.default.DQ")
missing = [n for n in range(N) if runs[n] == 0]
dup = [n for n in range(N) if runs[n] > 1]
print(f"delay={DELAY} messages={N} fetches={stats['fetches']} drops={stats['drops']} ran={sum(1 for n in range(N) if runs[n])} "
      f"missing={len(missing)} duplicated={len(dup)} stranded_acks={len(acks)}")
