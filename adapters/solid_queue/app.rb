# CHAOS_POISON_EVERY/CHAOS_POISON: poison-job test (crash kills the executing process; raise throws)
# Single-file Rails app hosting Solid Queue for the queue-chaos adapter (no generator, no config dir).
require "rails"
require "active_record/railtie"
require "active_job/railtie"
require "solid_queue"

GRACE_S = Integer(ENV.fetch("CHAOS_GRACE_MS", "25000")) / 1000.0
STUCK_S = Integer(ENV.fetch("CHAOS_STUCK_MS", "30000")) / 1000.0
THREADS = Integer(ENV.fetch("CHAOS_CONCURRENCY", "4"))

class ChaosApp < Rails::Application
  config.load_defaults 8.1
  config.eager_load = false
  config.logger = Logger.new($stderr, level: :warn)
  config.active_job.queue_adapter = :solid_queue
  config.solid_queue.shutdown_timeout = GRACE_S.seconds
  # CHAOS_STUCK_MS -> process_alive_threshold; heartbeat must be well below it or live processes get pruned.
  config.solid_queue.process_alive_threshold = STUCK_S.seconds
  config.solid_queue.process_heartbeat_interval = [STUCK_S / 3, 60].min.seconds
  config.secret_key_base = "queue-chaos-not-secret"
end
# pool: worker threads + polling thread + heartbeat + slack (same DB serves the dispatcher/supervisor in other procs)
ENV["DATABASE_URL"] = ENV.fetch("CHAOS_URL") + "?pool=#{THREADS + 6}"
ChaosApp.initialize!
ActiveRecord::Base.logger = nil
SolidQueue.logger = Logger.new($stderr, level: :warn)
ActiveJob::Base.logger = Logger.new($stderr, level: :warn)

def emit(kind, id)
  $stdout.syswrite("#{kind} #{id} #{ENV["CHAOS_WORKER_ID"]} #{(Time.now.to_f * 1000).to_i}\n")
end

class ChaosJob < ActiveJob::Base
  queue_as :chaos
  # Feature mode (feature mode): CHAOS_LIMIT_KEYS=K -> limits_concurrency to: 1 per key (id % K), Solid Queue's
  # default duration unless CHAOS_LIMIT_DURATION_S is set. Off by default; study runs never set it.
  if (CHAOS_K = ENV["CHAOS_LIMIT_KEYS"].to_i) > 0
    opts = { to: 1, key: ->(id, _ms) { "k#{id % CHAOS_K}" } }
    opts[:duration] = ENV["CHAOS_LIMIT_DURATION_S"].to_i.seconds if ENV["CHAOS_LIMIT_DURATION_S"]
    limits_concurrency(**opts)
  end
  retry_on StandardError, wait: 1.second, attempts: 25
  def perform(id, ms)
    emit("START", id)
    pe = ENV["CHAOS_POISON_EVERY"].to_i
    if pe > 1 && id % pe == pe - 2
      Process.kill(:KILL, Process.pid) if ENV["CHAOS_POISON"] == "crash"
      raise "poison job"
    end
    sleep(ms / 1000.0)
    emit("END", id)
  end
end

# Load Solid Queue's own schema once; serialize with an advisory lock (the schema uses force: :cascade, which would drop tables).
SCHEMA = Gem.loaded_specs["solid_queue"].full_gem_path + "/lib/generators/solid_queue/install/templates/db/queue_schema.rb"
conn = ActiveRecord::Base.connection
conn.execute("SELECT pg_advisory_lock(727274)")
begin
  unless conn.table_exists?(:solid_queue_jobs)
    ActiveRecord::Migration.suppress_messages { load SCHEMA }
  end
ensure
  conn.execute("SELECT pg_advisory_unlock(727274)")
end
