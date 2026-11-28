# queue-chaos adapter for Solid Queue (Postgres, ActiveJob). Protocol: see ../../README.md.
# CHAOS_STUCK_MS -> SolidQueue.process_alive_threshold (heartbeat-based): a dead process's claimed jobs are
# released/failed only once its last heartbeat is older than this and some live supervisor's maintenance prunes
# it. process_heartbeat_interval = min(STUCK/3, 60 s) so live processes are never pruned.
# Non-default: shutdown_timeout = CHAOS_GRACE_MS; alive_threshold/heartbeat as above; one worker process
# (queue "chaos", threads = CHAOS_CONCURRENCY, polling 0.1 s) + one dispatcher (polling 1 s, so 1 s retry
# waits are promoted promptly); no scheduler (no recurring tasks). Supervisor runs in async mode (worker+dispatcher as threads of one process): fork mode segfaulted in pg/libpq connect_start on macOS arm64 (pg 1.7.0 precompiled, Ruby 4.0.10).
# retry_on StandardError (1 s, 25 attempts). SIGTERM: SolidQueue::Supervisor's own graceful shutdown
# (workers stop claiming, wait up to shutdown_timeout, then still-claimed jobs are released back to ready).
# SIGKILL: jobs claimed by the dead process are NOT retried; once pruned (~alive_threshold + up to one maintenance
# interval after the last heartbeat) they land in solid_queue_failed_executions (ProcessPrunedError), so they are lost to the run.
require_relative "app"

cmd, *args = ARGV
case cmd
when "enqueue"
  start, stop, ms = args.map(&:to_i)
  (start...stop).each_slice(500) { |ids| ActiveJob.perform_all_later(ids.map { |i| ChaosJob.new(i, ms) }) }
when "work"
  ENV["CHAOS_WORKER_ID"] = args[0]
  SolidQueue::Supervisor.start(
    mode: :async, skip_recurring: true,
    config_file: File.join(__dir__, "config/queue.yml")
  )
else
  abort "usage: adapter enqueue <start> <end> <work_ms> | adapter work <worker_id>"
end
