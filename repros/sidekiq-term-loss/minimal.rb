# Minimal repro: a job pushed back at hard shutdown is lost when -t <= 2.
# REDIS_URL=redis://localhost:6379/15 ruby minimal.rb 1 10   (args: sidekiq -t, trials; try -t 1, 2, 3)
require "sidekiq"
class SlowJob
  include Sidekiq::Job
  def perform = sleep(30)
end
if $PROGRAM_NAME == __FILE__
  t = ARGV.fetch(0, "1"); trials = Integer(ARGV.fetch(1, "10")); lost = 0
  trials.times do
  Sidekiq.redis { |c| c.call("FLUSHDB") }
  pid = spawn("sidekiq", "-r", File.expand_path(__FILE__), "-c", "4", "-t", t, out: "sidekiq.log", err: [:child, :out])
  sleep 3
  SlowJob.perform_async
  sleep 1 + rand * 2 # TERM at a random point of the idle threads' 2 s BRPOP cycle
  Process.kill("TERM", pid)
  Process.wait(pid)
  left = Sidekiq.redis { |c| c.call("LLEN", "queue:default") }
  pushed = File.read("sidekiq.log")[/Pushed (\d+) jobs back/, 1].to_i
  lost += 1 if pushed == 1 && left == 0
  end
  puts "-t #{t}: interrupted job lost in #{lost}/#{trials} shutdowns (log said 'Pushed 1 jobs back to Redis')"
end
