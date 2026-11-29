// CHAOS_POISON_EVERY/CHAOS_POISON: poison-job test (crash kills the executing process; raise throws)
// queue-chaos adapter for Graphile Worker 0.18.0 (Postgres). Protocol: see ../../README.md.
// CHAOS_STUCK_MS -> IGNORED. Graphile Worker releases jobs locked by a dead worker only after a hard-coded
//   `interval '4 hours'` inside its SQL (get_job / complete_jobs); no option changes it. The only related knobs
//   (min/maxResetLockedInterval) just set how often the reset scan runs, not the 4 h threshold. Not hacked.
// Non-default settings: pollInterval 200 ms (default 2000) so runs drain fast; concurrency = CHAOS_CONCURRENCY;
//   gracefulShutdownAbortTimeout = CHAOS_GRACE_MS (default 5000): helpers.abortSignal fires that long after
//   shutdown starts; the job then emits CANCEL (only while running), rejects, and is failed and retried.
//   noHandleSignals: true, because the library's own SIGTERM handler switches to forceful shutdown after a fixed
//   5 s, which would break grace budgets > 5 s. We call runner.stop() (its graceful shutdown) on SIGTERM.
// Retries: maxAttempts 25. Backoff is Graphile's fixed SQL formula run_at += exp(least(attempts,10)) seconds
//   (~2.7 s, 7.4 s, 20 s ... capped ~6 h at attempt 10); not configurable, so retries are NOT ~1 s.
import { writeSync } from "node:fs";
import { run, runMigrations, makeWorkerUtils, Logger } from "graphile-worker";

const connectionString = process.env.CHAOS_URL;
// Graphile logs to stdout by default; route warnings/errors to stderr only (stdout is the protocol channel).
const logger = new Logger(() => (level, message) => {
  if (level === "warning" || level === "error") console.error(`graphile ${level}: ${message}`);
});
const emit = (kind, id) =>
  writeSync(1, `${kind} ${id} ${process.env.CHAOS_WORKER_ID || ""} ${Date.now()}\n`);
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

async function migrate() {
  for (let i = 0; ; i++) {
    try { await runMigrations({ connectionString, logger }); return; }
    catch (e) { if (i >= 20) throw e; await sleep(200 + Math.random() * 300); } // concurrent migrate race
  }
}
await migrate();

const [cmd, ...args] = process.argv.slice(2);
if (cmd === "enqueue") {
  const [start, end, workMs] = args.map(Number);
  const utils = await makeWorkerUtils({ connectionString, logger });
  for (let id = start; id < end; id++) {
    await utils.addJob("chaos", { id, workMs }, { maxAttempts: 25 });
  }
  await utils.release();
} else if (cmd === "work") {
  process.env.CHAOS_WORKER_ID = args[0];
  const runner = await run({
    connectionString,
    logger,
    concurrency: Number(process.env.CHAOS_CONCURRENCY || 4),
    pollInterval: 200,
    noHandleSignals: true,
    preset: { worker: { gracefulShutdownAbortTimeout: Number(process.env.CHAOS_GRACE_MS || 30000) } },
    taskList: {
      chaos: async (payload, helpers) => {
        const { id, workMs } = payload;
        emit("START", id);
        { const pe = Number(process.env.CHAOS_POISON_EVERY || 0), pid = id;
          if (pe > 1 && pid % pe === pe - 2) { if (process.env.CHAOS_POISON === "crash") process.kill(process.pid, "SIGKILL"); throw new Error("poison job"); } }
        await new Promise((resolve, reject) => {
          let done = false;
          const t = setTimeout(() => { done = true; resolve(); }, workMs);
          helpers.abortSignal.addEventListener("abort", () => {
            if (done) return;
            done = true; clearTimeout(t); emit("CANCEL", id); reject(new Error("aborted"));
          });
        });
        emit("END", id);
      },
    },
  });
  let stopping = false;
  const stop = async () => {
    if (stopping) return;
    stopping = true;
    try { await runner.stop(); } catch (e) { console.error("stop error:", e?.message); }
    process.exit(0);
  };
  process.on("SIGTERM", stop);
  process.on("SIGINT", stop);
  await runner.promise;
} else {
  console.error("usage: adapter enqueue <start> <end> <work_ms> | adapter work <worker_id>");
  process.exit(2);
}
