// CHAOS_POISON_EVERY/CHAOS_POISON: poison-job test (crash kills the executing process; raise throws)
// queue-chaos adapter for pg-boss (Postgres). Protocol: see ../../README.md.
// CHAOS_STUCK_MS -> queue heartbeatSeconds (min 10; a job whose worker stops heartbeating is retried).
// supervise/monitor intervals 1 s so detection time is set by heartbeatSeconds; retryDelay 1 s so runs
// drain. SIGTERM: boss.stop({ graceful: true, timeout: CHAOS_GRACE_MS }); running jobs' AbortSignal
// fires at the deadline (logged as CANCEL).
import { writeSync } from "node:fs";
import { PgBoss } from "pg-boss";

const Q = "chaos";
const stuckS = Math.max(10, Math.ceil(Number(process.env.CHAOS_STUCK_MS || 10000) / 1000));
const emit = (kind, id) =>
  writeSync(1, `${kind} ${id} ${process.env.CHAOS_WORKER_ID || ""} ${Date.now()}\n`);

const boss = new PgBoss({
  connectionString: process.env.CHAOS_URL,
  superviseIntervalSeconds: 1,
  monitorIntervalSeconds: 1,
});
boss.on("error", (e) => console.error("pg-boss error:", e?.message || e));
await boss.start();
try {
  await boss.createQueue(Q, { heartbeatSeconds: stuckS, retryLimit: 25, retryDelay: 1, expireInSeconds: 3600 });
} catch (e) {
  if (!/exist/i.test(String(e?.message))) throw e; // concurrent create by another process
}

const [cmd, ...args] = process.argv.slice(2);
if (cmd === "enqueue") {
  const [start, end, workMs] = args.map(Number);
  const jobs = [];
  for (let id = start; id < end; id++) jobs.push({ data: { id, workMs } });
  for (let i = 0; i < jobs.length; i += 500) await boss.insert(Q, jobs.slice(i, i + 500));
  await boss.stop({ graceful: false, close: true });
} else if (cmd === "work") {
  process.env.CHAOS_WORKER_ID = args[0];
  await boss.work(
    Q,
    { batchSize: 1, localConcurrency: Number(process.env.CHAOS_CONCURRENCY || 4), pollingIntervalSeconds: 0.5 },
    async ([job]) => {
      emit("START", job.data.id);
      { const pe = Number(process.env.CHAOS_POISON_EVERY || 0), pid = job.data.id;
        if (pe > 1 && pid % pe === pe - 2) { if (process.env.CHAOS_POISON === "crash") process.kill(process.pid, "SIGKILL"); throw new Error("poison job"); } }
      await new Promise((resolve, reject) => {
        // pg-boss also aborts the signal after a job finishes (cleanup); only count aborts while running
        let done = false;
        const t = setTimeout(() => { done = true; resolve(); }, job.data.workMs);
        job.signal?.addEventListener("abort", () => {
          if (done) return;
          done = true; clearTimeout(t); emit("CANCEL", job.data.id); reject(new Error("aborted"));
        });
      });
      emit("END", job.data.id);
    },
  );
  process.on("SIGTERM", async () => {
    await boss.stop({ graceful: true, timeout: Number(process.env.CHAOS_GRACE_MS || 30000) });
    process.exit(0);
  });
} else {
  console.error("usage: adapter enqueue <start> <end> <work_ms> | adapter work <worker_id>");
  process.exit(2);
}
