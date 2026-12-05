# CHAOS_POISON_EVERY/CHAOS_POISON: poison-job test (crash kills the executing process; raise throws)
# CHAOS_JOB=cpu: busy-loop instead of sleep (slow-consumer test)
# Single-file Rails app hosting GoodJob for the queue-chaos adapter (no generator, no config dir).
require "rails"
require "active_record/railtie"
require "active_job/railtie"
require "good_job"

class ChaosApp < Rails::Application
  config.load_defaults 8.1
  config.eager_load = false
  config.logger = Logger.new($stderr, level: :warn)
  config.active_job.queue_adapter = :good_job
  config.good_job.execution_mode = :external
  config.good_job.enable_cron = false
  config.good_job.retry_on_unhandled_error = false
  config.good_job.shutdown_timeout = Integer(ENV.fetch("CHAOS_GRACE_MS", "25000")) / 1000.0
  config.good_job.threads = Integer(ENV.fetch("CHAOS_CONCURRENCY", "4"))
  config.good_job.queues = "chaos"
  config.good_job.poll_interval = 1
  config.secret_key_base = "queue-chaos-not-secret"
end
ENV["DATABASE_URL"] = ENV.fetch("CHAOS_URL")
ChaosApp.initialize!
ActiveRecord::Base.logger = nil
GoodJob.logger = Logger.new($stderr, level: :warn)
ActiveJob::Base.logger = Logger.new($stderr, level: :warn)

def emit(kind, id)
  $stdout.syswrite("#{kind} #{id} #{ENV["CHAOS_WORKER_ID"]} #{(Time.now.to_f * 1000).to_i}\n")
end

class ChaosJob < ActiveJob::Base
  queue_as :chaos
  retry_on StandardError, wait: 1.second, attempts: 25
  # Feature mode (feature mode): CHAOS_LIMIT_KEYS=K -> GoodJob perform_limit 1 per key (id % K). Exceeding the limit
  # raises before perform (no START line) and is retried every 1 s. Off by default; study runs never set it.
  if (CHAOS_K = ENV["CHAOS_LIMIT_KEYS"].to_i) > 0
    include GoodJob::ActiveJobExtensions::Concurrency
    good_job_control_concurrency_with(perform_limit: 1, key: -> { "k#{arguments.first % CHAOS_K}" })
    retry_on GoodJob::ActiveJobExtensions::Concurrency::ConcurrencyExceededError, wait: 1.second, attempts: Float::INFINITY
  end
  def perform(id, ms)
    emit("START", id)
    pe = ENV["CHAOS_POISON_EVERY"].to_i
    if pe > 1 && id % pe == pe - 2
      Process.kill(:KILL, Process.pid) if ENV["CHAOS_POISON"] == "crash"
      raise "poison job"
    end
    if ENV["CHAOS_JOB"] == "cpu"
      t = Process.clock_gettime(Process::CLOCK_MONOTONIC); x = 0
      x = (x * 31 + 7) % 1000003 while Process.clock_gettime(Process::CLOCK_MONOTONIC) - t < ms / 1000.0
    else
      sleep(ms / 1000.0)
    end
    emit("END", id)
  end
end

# create tables once; concurrent callers can race on DDL, so retry
require_relative "db/create_good_jobs"
20.times do |i|
  break if ActiveRecord::Base.connection.table_exists?(:good_jobs)
  begin
    CreateGoodJobs.new.migrate(:up)
  rescue ActiveRecord::StatementInvalid
    ActiveRecord::Base.connection_pool.disconnect!
    sleep 0.1 + 0.05 * i
  end
end
# Repro-only experiment (repros/goodjob-pg-restart): never set by chaos.py.
if ENV["GJ_PATCH_INACTIVE"] == "1"
  GoodJob::Process.class_eval do
    scope :inactive, (lambda do
      query = joins_advisory_locks
      stale = arel_table[:updated_at].lt((GoodJob::Process::STALE_INTERVAL * 2).ago)
      query.where(lock_type: :advisory).advisory_unlocked.where(stale)
        .or(query.where(lock_type: nil).where(arel_table[:updated_at].lt(GoodJob::Process::EXPIRED_INTERVAL.ago)))
    end)
  end
end
