# queue-chaos adapter for Sidekiq OSS (Redis). Protocol: see ../../README.md.
# Sidekiq OSS uses BasicFetch (BRPOP): a job is removed from Redis when fetched, so a SIGKILLed
# worker's in-flight jobs are lost (documented; reliable fetch is Sidekiq Pro). CHAOS_STUCK_MS has
# no OSS equivalent and is ignored. SIGTERM: Sidekiq's own shutdown with -t = CHAOS_GRACE_MS;
# jobs still running at the deadline get Sidekiq::Shutdown raised and are pushed back to Redis.
require_relative "job"

cmd, *args = ARGV
case cmd
when "enqueue"
  start, stop, work_ms = args.map(&:to_i)
  (start...stop).each_slice(1000) do |ids|
    Sidekiq::Client.push_bulk("class" => ChaosJob, "args" => ids.map { |i| [i, work_ms] })
  end
when "work"
  ENV["CHAOS_WORKER_ID"] = args[0]
  require "sidekiq/cli"
  grace = [(ENV.fetch("CHAOS_GRACE_MS", "25000").to_i / 1000.0).ceil, 1].max
  cli = Sidekiq::CLI.instance
  cli.parse(["-r", File.join(__dir__, "job.rb"), "-q", "chaos", "-c", ENV.fetch("CHAOS_CONCURRENCY", "4"),
             "-t", grace.to_s])
  cli.run
else
  abort "usage: adapter enqueue <start> <end> <work_ms> | adapter work <worker_id>"
end
