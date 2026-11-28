# Usage: REDIS_URL=redis://localhost:6390/0 ruby -rbundler/setup repro.rb [trials]
# Each trial: start `sidekiq -c 4 -t 1`, push one 5 s job (forces hard shutdown at the 1 s deadline),
# send SIGTERM, push 20 short jobs spread over the next 1.5 s, wait for exit, then count.
# Every job must end up either done or back in the queue; anything else is lost.
require_relative "job"
require "redis-client"
R = RedisClient.new(url: ENV.fetch("REDIS_URL"))
trials = (ARGV[0] || 10).to_i
total_lost = 0
trials.times do |t|
  R.call("FLUSHDB")
  pid = spawn("sidekiq", "-r", File.join(__dir__, "job.rb"), "-q", "repro", "-c", "4", "-t", "1",
              out: "sk.log", err: [:child, :out])
  sleep 4 # boot
  Sidekiq::Client.push("class" => ReproJob, "args" => [0, 5000])
  sleep 0.5
  Process.kill("TERM", pid)
  ids = (1..20).to_a
  ids.each { |i| Sidekiq::Client.push("class" => ReproJob, "args" => [i, 50]); sleep 0.075 }
  Process.wait(pid)
  done = R.call("SMEMBERS", "done").map(&:to_i)
  queued = R.call("LRANGE", "queue:repro", 0, -1).map { |j| JSON.parse(j)["args"][0] }
  lost = ([0] + ids) - done - queued
  total_lost += lost.size
  puts "trial #{t + 1}: done=#{done.size} requeued=#{queued.size} lost=#{lost.inspect}"
end
puts "TOTAL lost=#{total_lost} over #{trials} trials (21 jobs each)"
