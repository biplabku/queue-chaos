# CHAOS_POISON_EVERY/CHAOS_POISON: poison-job test (crash kills the executing process; raise throws)
# CHAOS_JOB=cpu: busy-loop instead of sleep (slow-consumer test)
# Job class + Redis config, loaded by both the client (enqueue) and the Sidekiq server (-r).
require "sidekiq"

URL = ENV.fetch("CHAOS_URL")
Sidekiq.configure_client { |c| c.redis = { url: URL } }
Sidekiq.configure_server { |c| c.redis = { url: URL } }

def emit(kind, id)
  $stdout.syswrite("#{kind} #{id} #{ENV["CHAOS_WORKER_ID"]} #{(Time.now.to_f * 1000).to_i}\n")
end

class ChaosJob
  include Sidekiq::Job
  sidekiq_options queue: "chaos", retry: 25

  def perform(id, work_ms)
    emit("START", id)
    pe = ENV["CHAOS_POISON_EVERY"].to_i
    if pe > 1 && id % pe == pe - 2
      Process.kill(:KILL, Process.pid) if ENV["CHAOS_POISON"] == "crash"
      raise "poison job"
    end
    begin
      if ENV["CHAOS_JOB"] == "cpu"
        t = Process.clock_gettime(Process::CLOCK_MONOTONIC); x = 0
        x = (x * 31 + 7) % 1000003 while Process.clock_gettime(Process::CLOCK_MONOTONIC) - t < work_ms / 1000.0
      else
        sleep(work_ms / 1000.0)
      end
    rescue Sidekiq::Shutdown
      emit("CANCEL", id)
      raise
    end
    emit("END", id)
  end
end

# CHAOS_TRACE=1: log (stderr) when Redis hands a job to a thread (FETCH) and when Sidekiq runs it
# (PROCESS), to locate where a lost job disappears. Off by default; not used for headline runs.
if ENV["CHAOS_TRACE"] == "1"
  require "sidekiq/fetch"
  require "sidekiq/processor"
  require "json"
  trace = ->(kind, uow) {
    id = (JSON.parse(uow.job)["args"][0] rescue "?")
    $stderr.syswrite("#{kind} #{id} #{ENV["CHAOS_WORKER_ID"]} #{(Time.now.to_f * 1000).to_i} #{Thread.current.object_id}\n")
  }
  Sidekiq::BasicFetch.prepend(Module.new do
    define_method(:retrieve_work) { super().tap { |u| trace.("FETCH", u) if u } }
  end)
  Sidekiq::Processor.prepend(Module.new do
    define_method(:process) { |uow| trace.("PROCESS", uow); super(uow) }
    define_method(:fetch) { super().tap { |j| $stderr.syswrite("FETCHED_NIL #{Thread.current.object_id}\n") if j.nil? && @done } }
  end)
end
