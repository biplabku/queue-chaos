# CHAOS_POISON_EVERY/CHAOS_POISON: poison-job test (crash kills the executing process; raise throws) (resque: the forked child dies, not the worker)
# Job class + Redis config. Loaded once via require_relative from adapter.rb (never run as a script).
require "resque"

Resque.redis = ENV.fetch("CHAOS_URL")

def emit(kind, id)
  $stdout.syswrite("#{kind} #{id} #{ENV["CHAOS_WORKER_ID"]} #{(Time.now.to_f * 1000).to_i}\n")
end

class ChaosJob
  @queue = "chaos"

  def self.perform(id, work_ms)
    emit("START", id)
    pe = ENV["CHAOS_POISON_EVERY"].to_i
    if pe > 1 && id % pe == pe - 2
      Process.kill(:KILL, Process.pid) if ENV["CHAOS_POISON"] == "crash"
      raise "poison job"
    end
    begin
      sleep(work_ms / 1000.0)
    rescue SignalException # Resque::TermException when the worker TERMs the child at the deadline
      emit("CANCEL", id)
      raise
    end
    emit("END", id)
  end
end
