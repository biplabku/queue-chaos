# Sidekiq OSS: a job pushed back at hard shutdown is lost when `-t` <= 2

Sidekiq 8.1.7 (latest, 2026-11-28), Ruby 4.0.10, Redis 7, BasicFetch (no Pro).

## Result (repro2.rb, one process, 4 threads, one 15 s job, SIGTERM)
| `-t` | other jobs pushed | lost / trials |
|---|---|---|
| 1 | none | 6/6 trials lose the interrupted job |
| 2 | none | 6/6 |
| 3 | none | 0/6 |
| 1 | 20, 0.6 s after TERM | 12 jobs over 6 trials |
| 2 | 20, 1.6 s after TERM | 12 jobs over 6 trials |
| 2 | 20, 1.0 s after TERM | 0 |
| 3, 5 | 20, before/after deadline | 0 (16 trials) |
Sidekiq logs `Pushed 1 jobs back to Redis`, but the job is neither in `queue:repro` nor run again.

## Mechanism (traced: REPRO_TRACE=1)
1. `Manager#wait_for` returns once remaining <= PAUSE_TIME (0.5 s), so hard shutdown starts at ~t-0.5 s.
2. Idle processor threads are still blocked in `BRPOP ... 2` (BasicFetch::TIMEOUT = 2 s) issued before TERM;
   they leave only when that call returns. With effective timeout < 2 s they are still blocked.
3. `hard_shutdown` calls `bulk_requeue` (job back in Redis), then `processor.kill` on every worker.
4. Redis immediately serves the requeued job to one of the blocked BRPOPs of the same process; that thread
   gets `Sidekiq::Shutdown` (trace: `brpop-return 0` then `brpop-raised Sidekiq::Shutdown`, same ms) -> dropped.
5. `Thread#raise` does not cancel the server-side BRPOP; connections stay open until exit (~0.5 s), so jobs
   pushed in that window are delivered to sockets nobody reads -> lost.
With `-t >= 3` every idle thread has returned from BRPOP (and exited, since @done) before the deadline.

## Run
docker run -d --name sk-repro-redis -p 6390:6379 redis:7
BUNDLE_GEMFILE=../../adapters/sidekiq/Gemfile BUNDLE_PATH=../../adapters/sidekiq/vendor/bundle \
REDIS_URL=redis://localhost:6390/0 SK_T=1 DELAY=0 bundle exec ruby repro2.rb 6 none noB
(args: trials, single|bulk|none, withB|noB; env SK_T = sidekiq -t, DELAY = s after TERM before pushing)
