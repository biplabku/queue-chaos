# dramatiq RedisBroker: lost fetch reply strands messages (Bogdanp/dramatiq#925)

run.py puts a TCP proxy in front of Redis. Every 5th fetch, the proxy lets the dispatch script run and drops its
reply, closing the connection. 200 messages, 4 worker threads, dramatiq master f9fa7da, redis-py 8.2.0, Redis 7.2.
Results: results.txt (v1/v2), results-v3.txt (final; stock rerun alongside: 39, 36, 44). "stranded_acks" = ids left in this live broker's ack set at the end.

| build | trials | missing / 200 | duplicated | stranded acks |
|---|---|---|---|---|
| stock (f9fa7da) | 3 | 29, 42, 43 | 0 | = missing |
| fix v1: reconcile only when a consumer is replaced | 3 | 48, 40, 46 | 0 | = missing |
| fix v2: reconcile before a fetch, at most every heartbeat_timeout/4 | 3 | 0, 0, 0 | 0 | 0 |
| fix v3 (final: Lua reconcile, reconcile_interval option, worker requeues delayed msgs) | 8 | 0 x8 | 0 | 0 |
| stock, all messages delayed 2 s (`run.py 200 5 2000`) | 3 | 35, 40, 47 | 0 | = missing |
| fix v3, all messages delayed 2 s | 3 | 0, 0, 0 | 0 | 0 |

Why v1 failed: redis-py 8.2's default Retry (10 attempts, ConnectionError/TimeoutError) re-runs the fetch script
after the lost reply, so the consumer never sees the error; the first run's messages stay in the ack set and the
second run's are returned. The original report (real `docker restart`) also saw ConnectionClosed + consumer restart.
Fix branch: biplabku/dramatiq fix-redis-stranded-acks. Usage: python -I run.py 200 5 [delay_ms] (Redis on 6379).
