# queue-chaos adapter for Resque 3.x (Redis). Protocol: see ../../README.md.
# CHAOS_STUCK_MS: no equivalent (Resque has no lease/visibility timeout); ignored.
# Retries: none built in (no plugins); a job that is interrupted/failed goes to the "failed" list
#   and is NOT re-run. A SIGKILLed worker's in-flight job was already LPOPed, so it is never re-run
#   (the worker is only pruned later via heartbeat expiry, recording a PruneDeadWorkerDirtyExit failure).
# Concurrency: a Resque::Worker runs one job at a time (forking a child per job). `work` therefore
#   forks CHAOS_CONCURRENCY Resque::Worker processes, forwards TERM/INT/QUIT to them, and waits.
#   All print the same worker_id.
# SIGTERM: Resque's own TERM_CHILD mode (TERM => shutdown!): the worker waits RESQUE_PRE_SHUTDOWN_TIMEOUT
#   (= CHAOS_GRACE_MS) for the running child to finish, then TERMs the child (job gets
#   Resque::TermException -> CANCEL printed, job recorded as failed, not requeued), then KILLs it after
#   RESQUE_TERM_TIMEOUT (set to 1 s). Default Resque TERM (no TERM_CHILD) kills the child immediately;
#   GRACEFUL_TERM=1 would wait forever with no deadline, so it is not used.
grace = (ENV.fetch("CHAOS_GRACE_MS", "25000").to_i / 1000.0)
ENV["TERM_CHILD"] = "1"
ENV["RESQUE_PRE_SHUTDOWN_TIMEOUT"] = grace.to_s
ENV["RESQUE_TERM_TIMEOUT"] = "1"
ENV["INTERVAL"] = "0.2"
require_relative "job"

cmd, *args = ARGV
case cmd
when "enqueue"
  start, stop, work_ms = args.map(&:to_i)
  (start...stop).each { |i| Resque.enqueue_to("chaos", ChaosJob, i, work_ms) }
when "work"
  ENV["CHAOS_WORKER_ID"] = args[0]
  n = ENV.fetch("CHAOS_CONCURRENCY", "4").to_i
  parent = Process.pid
  pids = n.times.map do
    fork do
      # The harness SIGKILLs only this parent; a real crash (OOM, node loss) takes every worker with it.
      # Without this, orphaned Resque workers keep consuming jobs and contaminate the run.
      Thread.new { loop { Process.kill(:KILL, Process.pid) if Process.ppid != parent; sleep 0.1 } }
      Resque.redis.redis._client.close rescue nil
      w = Resque::Worker.new("chaos")
      w.work(0.2)
      exit!(0)
    end
  end
  %w[TERM INT QUIT].each { |s| trap(s) { pids.each { |p| Process.kill(s, p) rescue nil } } }
  Process.waitall
else
  abort "usage: adapter enqueue <start> <end> <work_ms> | adapter work <worker_id>"
end
