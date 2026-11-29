// CHAOS_POISON_EVERY/CHAOS_POISON: poison-job test (crash kills the executing process; raise throws)
// queue-chaos adapter for BullMQ (Redis). Protocol: see ../../README.md.
// CHAOS_JOB=cpu: busy-loop instead of sleep (slow-consumer test); CHAOS_JOB=block: Atomics.wait.
// CHAOS_STUCK_MS -> lockDuration and stalledInterval (BullMQ's stalled-job detection).
// maxStalledCount stays at BullMQ's default (1).
import { writeSync } from "node:fs";
import { Queue, Worker } from "bullmq";
import IORedis from "ioredis";

const url = new URL(process.env.CHAOS_URL);
// BullMQ 6 in ESM wants a constructed client; Workers need maxRetriesPerRequest: null
const connection = new IORedis({ host: url.hostname, port: Number(url.port || 6379), maxRetriesPerRequest: null });
const stuck = Number(process.env.CHAOS_STUCK_MS || 2000);
const QUEUE = "chaos";

// synchronous write: a SIGKILL right after a job must not lose its END line
const emit = (kind, id) =>
  writeSync(1, `${kind} ${id} ${process.env.CHAOS_WORKER_ID || ""} ${Date.now()}\n`);

const [cmd, ...args] = process.argv.slice(2);
if (cmd === "enqueue") {
  const [start, end, workMs] = args.map(Number);
  const q = new Queue(QUEUE, { connection });
  const jobs = [];
  for (let id = start; id < end; id++) jobs.push({ name: "chaos", data: { id, workMs } });
  await q.addBulk(jobs);
  await q.close();
  await connection.quit();
} else if (cmd === "work") {
  process.env.CHAOS_WORKER_ID = args[0];
  const worker = new Worker(
    QUEUE,
    async (job) => {
      emit("START", job.data.id);
      { const pe = Number(process.env.CHAOS_POISON_EVERY || 0), pid = job.data.id;
        if (pe > 1 && pid % pe === pe - 2) { if (process.env.CHAOS_POISON === "crash") process.kill(process.pid, "SIGKILL"); throw new Error("poison job"); } }
      if (process.env.CHAOS_JOB === "cpu") { const t = performance.now(); let x = 0; while (performance.now() - t < job.data.workMs) x = (x * 31 + 7) % 1000003; }
      else if (process.env.CHAOS_JOB === "block") Atomics.wait(new Int32Array(new SharedArrayBuffer(4)), 0, 0, job.data.workMs);
      else await new Promise((r) => setTimeout(r, job.data.workMs));
      emit("END", job.data.id);
    },
    {
      connection,
      concurrency: Number(process.env.CHAOS_CONCURRENCY || 4),
      lockDuration: stuck,
      stalledInterval: stuck,
    },
  );
  worker.on("error", (e) => console.error("worker error:", e?.message || e));
  worker.on("failed", (job, e) => console.error(`job ${job?.data?.id} failed: ${e?.message}`));
} else {
  console.error("usage: adapter enqueue <start> <end> <work_ms> | adapter work <worker_id>");
  process.exit(2);
}
