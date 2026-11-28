# Closer to the harness: process A (-t 1) runs a 5 s job and gets SIGTERM; process B stays up.
# 0.6 s after the TERM, 20 short jobs are pushed in ONE bulk LPUSH (push_bulk), like the harness.
# Every job must end up done (SADD done) or back in queue:repro; anything else is lost.
# Usage: REDIS_URL=... ruby -rbundler/setup repro2.rb [trials] [bulk|single] [withB|noB]
require_relative "job"
require "redis-client"
R = RedisClient.new(url: ENV.fetch("REDIS_URL"))
trials = (ARGV[0] || 10).to_i; mode = ARGV[1] || "bulk"; withb = (ARGV[2] || "withB") == "withB"
start = ->(name) { spawn({ "PROC" => name }, "sidekiq", "-r", File.join(__dir__, "job.rb"), "-q", "repro",
                         "-c", "4", "-t", ENV.fetch("SK_T", "1"), out: "sk-#{name}.log", err: [:child, :out]) }
total = 0
trials.times do |t|
  R.call("FLUSHDB")
  b = start.("B") if withb
  a = start.("A")
  sleep 4
  Sidekiq::Client.push("class" => ReproJob, "args" => [0, 15000])
  sleep 0.5
  Process.kill("TERM", a)
  sleep Float(ENV.fetch("DELAY", "0.6"))
  ids = mode == "none" ? [] : (1..20).to_a
  if mode == "bulk"
    Sidekiq::Client.push_bulk("class" => ReproJob, "args" => ids.map { |i| [i, 300] })
  else
    ids.each { |i| Sidekiq::Client.push("class" => ReproJob, "args" => [i, 300]) }
  end
  Process.wait(a)
  sleep 3 # let B finish
  if b then Process.kill("TERM", b); Process.wait(b) end
  done = R.call("SMEMBERS", "done").map(&:to_i)
  queued = R.call("LRANGE", "queue:repro", 0, -1).map { |j| JSON.parse(j)["args"][0] }
  lost = ([0] + ids) - done - queued
  total += lost.size
  puts "trial #{t + 1}: done=#{done.size} queued=#{queued.size} lost=#{lost.inspect}"
end
puts "TOTAL #{mode} #{withb ? "withB" : "noB"}: lost=#{total} over #{trials} trials"
