# D12b build notes (2026-12-05)

Make new work copies with `mkwork.sh <lib> <version>` (validates its arguments; an unchecked one-off copy once left
stray `<version>-/<lib>/` folders in the repo root, 2026-12-06), then pin the version inside the copy.

Replays are built, not run. All dirs under experiments/historical/work/. Script: experiments/historical/run_d12b.sh (QC_INSTANCE=3, output results-d12b/).
Pinned-version check = version read from the loaded package (node require, pip list, bundle exec Gem.loaded_specs, mix Application.spec, Cargo.lock);
adapter start check = syntax/compile + start up to the first broker connect (no broker running).
Ruby libs share one bundle dir per lib (work/_bundle-<lib>, seeded from the adapters/<lib> vendor copy); built with work/_mkruby.sh. JS: `npm install` per dir (agenda needs --legacy-peer-deps: @agendajs/mongo-backend@4.0.5 peers agenda@6.2.8; imports verified for all 4).

| row | lib | buggy dir | fixed dir | status |
|---|---|---|---|---|
| 1 | graphile-worker | graphile-worker-0.17.3 | graphile-worker-0.18.0 | READY. Adapter change (env-gated, both dirs): CHAOS_LIMIT_KEYS=K enqueues into named queue k(id%K); CHAOS_LOCALQUEUE=N sets worker.localQueue.size. Run uses 4 and 50 + keycheck. |
| 2 | agenda | agenda-6.2.5 | agenda-6.2.6 | READY |
| 3 | agenda | agenda-6.2.5 | agenda-6.2.6 | READY |
| 4 | agenda | agenda-6.2.7 | agenda-6.2.8 | READY |
| 5 | solid_queue | solid_queue-1.7.0 | solid_queue-1.7.1 | READY |
| 6 | solid_queue | solid_queue-1.6.0 | solid_queue-1.7.0 | READY |
| 7 | solid_queue | solid_queue-1.4.0 | solid_queue-1.5.0 | READY (CHAOS_LIMIT_KEYS=4 + keycheck) |
| 8 | solid_queue | solid_queue-1.1.4 | solid_queue-1.1.5 | READY (CHAOS_LIMIT_KEYS=4 + keycheck) |
| 9 | solid_queue | solid_queue-1.7.1 | solid_queue-1.7.2 | READY (CHAOS_LIMIT_KEYS=4 + keycheck) |
| 10 | solid_queue | solid_queue-1.7.0 | solid_queue-1.7.1 | READY (adapter already runs the supervisor in async mode) |
| 11 | solid_queue | solid_queue-1.3.1 | solid_queue-1.3.2 | READY (CHAOS_LIMIT_KEYS=4 + keycheck) |
| 12 | good_job | good_job-4.20.0 | good_job-4.21.0 | READY (CHAOS_LIMIT_KEYS=4 + keycheck) |
| 13 | resque | resque-3.0.0 | resque-3.1.0 | READY |
| 14 | pg-boss | pg-boss-12.36.0 | pg-boss-12.37.0 | READY |
| 15 | rq | rq-2.12.0 | rq-3.0.0 | READY. Adapter change (env-gated, both dirs): CHAOS_RQ_SCHEDULER=1 -> work(with_scheduler=True). |
| 16 | kombu (via celery) | celery-5.6.2 (kombu 5.6.2) | celery-5.6.2-kombu-5.7.0 (celery 5.6.2, kombu 5.7.0) | READY (kombu-only A/B; CHAOS_MODE=reliable; macOS wrapper sets FORKED_BY_MULTIPROCESSING=1) |
| 17 | kombu (via celery) | celery-5.6.2 | celery-5.6.2-kombu-5.7.0 | READY (same dirs, trigger and settings as row 16; run_d12b.sh does not repeat it) |
| 18 | celery | celery-5.6.3 (kombu 5.6.2) | celery-5.7.0 (kombu 5.7.0) | READY (reliable mode). Fixed dir changes kombu too (5.7.0 is its natural pin). |
| 19 | celery | celery-5.6.2 (kombu 5.6.2) | celery-5.6.3 (kombu 5.6.2) | READY (reliable mode). Row notes the fix is a backport (compare diverged); 5.6.3 contains it by release notes. |
| 20 | arq | arq-0.25.0 | arq-0.26.0 | READY. redis client pinned to 4.6.0 in both (arq 0.26 needs redis<5; adapters/arq uses 5.3.1), so only arq differs. |
| 21 | apalis | apalis-0.6.3 | apalis-0.6.4 | READY. Adapter rewritten for the 0.6 API (adapters/apalis targets 1.2): Redis only, no heartbeat/keep-alive mapping of CHAOS_STUCK_MS (0.6 defaults), same protocol. Cargo.lock: apalis/apalis-redis = 0.6.3 or 0.6.4, apalis-core 0.6.4 in both. Compiles; start not testable without redis (connect retries forever). |
| 22 | oban | oban-2.24.0 | oban-2.24.1 | READY (mix.exs pinned, mix.lock regenerated; Application.spec vsn verified) |
| 23 | oban | oban-2.24.0 | oban-2.24.1 | READY (same dirs as row 22, trigger broker-restart) |
| 24 | sidekiq | sidekiq-8.1.2 | sidekiq-8.1.3 | READY. Adapter change (env-gated, both dirs): CHAOS_CAPSULES=2 adds a second capsule "second" on queue chaos via Sidekiq.configure_server. Not exercised against a live Redis. |

Totals: 24 READY, 0 COULD-NOT-BUILD.
Not verified (needs a running broker): that the solid_queue 1.1.x/1.3.x schema loads and runs under Rails 8.1 (the adapter loads each gem's own queue_schema.rb, so it should), localQueue/capsule options actually taking effect, and that CHAOS_LIMIT_KEYS works on old good_job/solid_queue.
run_d12b.sh adds --supervise to every run and runs each version with 1 no-fault run + 3 seeds (row 17 folded into row 16).
