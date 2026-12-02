# queue-chaos adapter for GoodJob (Postgres, ActiveJob). Protocol: see ../../README.md.
# GoodJob holds a Postgres advisory lock per running job; a crashed worker's session ends, the lock is
# released and the job is picked up again. No lease timeout, so CHAOS_STUCK_MS is ignored. Non-default:
# retry_on StandardError (1 s, 25 attempts) so interrupted jobs drain. SIGTERM: GoodJob's own shutdown
# with shutdown_timeout = CHAOS_GRACE_MS; jobs still running then are interrupted and retried later.
require_relative "app"

cmd, *args = ARGV
case cmd
when "enqueue"
  start, stop, ms = args.map(&:to_i)
  (start...stop).each_slice(500) { |ids| ActiveJob.perform_all_later(ids.map { |i| ChaosJob.new(i, ms) }) }
when "work"
  ENV["CHAOS_WORKER_ID"] = args[0]
  require "good_job/cli"
  GoodJob::CLI.log_to_stdout = false
  GoodJob::CLI.start(["start"])
else
  abort "usage: adapter enqueue <start> <end> <work_ms> | adapter work <worker_id>"
end
