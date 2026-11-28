# Minimal Sidekiq OSS job for the shutdown-loss repro: records completion in Redis (SADD done).
require "sidekiq"
Sidekiq.configure_server { |c| c.redis = { url: ENV.fetch("REDIS_URL"), id: "#{ENV.fetch("PROC", "p")}-#{Process.pid}" } }
Sidekiq.configure_client { |c| c.redis = { url: ENV.fetch("REDIS_URL") } }
class ReproJob
  include Sidekiq::Job
  sidekiq_options queue: "repro", retry: false
  def perform(id, ms)
    sleep(ms / 1000.0)
    Sidekiq.redis { |r| r.call("SADD", "done", id) }
  end
end

if ENV["REPRO_TRACE"] == "1" && defined?(Sidekiq::CLI)
  require "sidekiq/fetch"
  t0 = ->() { (Process.clock_gettime(Process::CLOCK_REALTIME) * 1000).to_i % 100000 }
  log = ->(s) { $stderr.syswrite("TRACE #{t0.()} tid=#{Thread.current.object_id} #{s}\n") }
  Sidekiq::BasicFetch.prepend(Module.new do
    define_method(:retrieve_work) do
      log.("brpop-enter")
      begin
        u = super()
        log.("brpop-return #{u ? JSON.parse(u.job)["args"][0] : "nil"}")
        u
      rescue Exception => e
        log.("brpop-raised #{e.class}")
        raise
      end
    end
  end)
  Sidekiq::BasicFetch::UnitOfWork.prepend(Module.new do
    define_method(:requeue) { log.("requeue #{JSON.parse(job)["args"][0]}"); super() }
  end)
end
