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
    begin
      sleep(work_ms / 1000.0)
    rescue SignalException # Resque::TermException when the worker TERMs the child at the deadline
      emit("CANCEL", id)
      raise
    end
    emit("END", id)
  end
end
