# dramatiq 2.2.1 RedisBroker: messages fetched just before a Redis restart are stranded in a live worker's ack set

run.sh: one worker (dramatiq.Worker, 4 threads -> prefetch 8), 600 jobs x 300 ms, Redis 7.2 restarted
(`docker restart`) 10 times 2 s apart, then 90 s idle. Afterwards counts END lines and the dramatiq:* keys.

| setup | trials with stranded messages | stranded per trial |
|---|---|---|
| queue-chaos D10 broker-restart (3 workers, 20 jobs/s, 3 restarts) | 1/6 | 8 |
| run.sh, 5 restarts (out-2..8) | 1/7 | 4 |
| run.sh, 10 restarts (ab-summary.txt, "stock" rows) | 1/8 | 4 |
| run.sh, 10 restarts, all-defaults RedisBroker (defaults-summary.txt + big-summary.txt "defaults") | 2/30 | 1, 4 |
| run.sh, 10 restarts, queue-chaos adapter config (big-summary.txt "adapter") | 0/20 | - |

Every time the stranded ids are one consecutive fetch right after a restart: with 4 jobs running the worker fetches
`prefetch - outstanding` = 4 more, those 4 never start, and they stay in `dramatiq:__acks__.<broker_id>.chaos` with
their bodies in `dramatiq:chaos.msgs` while the same worker keeps heartbeating and processes the rest of the queue.
Maintenance only requeues the ack sets of workers whose heartbeat expired, so they are not retried while this worker
lives. Likely cause: the fetch script runs (moving the messages to the ack set) but the reply is lost when Redis
shuts the connection. A patch that hands the old consumer's message_cache to the new consumer did not change the
result ("patched" rows), which fits the lost-reply explanation. No tested fix. The all-defaults rows use ad-defaults/adapter.py (`RedisBroker(url=...)`, nothing overridden),
so this is not caused by the adapter's heartbeat_timeout/maintenance_chance settings. It is rare: 5 of 71 trials overall.
Checked 2026-11-29 against dramatiq main (v2.2.1 latest); no existing issue found.
