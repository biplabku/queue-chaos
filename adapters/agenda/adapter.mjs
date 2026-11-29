// CHAOS_POISON_EVERY/CHAOS_POISON: poison-job test (crash kills the executing process; raise throws)
// queue-chaos adapter for Agenda 6.x (MongoDB). Protocol: see ../../README.md.
// CHAOS_URL is a mongodb:// URL. Agenda 6 splits storage into @agendajs/mongo-backend (pinned) + mongodb driver.
// CHAOS_STUCK_MS -> job definition lockLifetime: a job whose lockedAt is older than this is considered
//   abandoned and gets re-locked and RE-RUN by any worker (this is Agenda's only crash recovery).
//   Caveat: a job legitimately running longer than lockLifetime is also re-run (duplicate); work_ms must stay below it.
// Non-default settings: processEvery 200 ms (default 5 s) so pickup is fast; concurrency =
//   CHAOS_CONCURRENCY (default 5);
//   lockLimit: Agenda default (0) unless CHAOS_AGENDA_LOCKLIMIT=concurrency. Under investigation: with the default a
//   worker may lock more runnable jobs than it runs and renew only running ones, so queued-but-locked jobs could expire
//   and run twice (seen once standalone; see experiments/agenda-locklimit/). defaultLockLifetime = lockLifetime = CHAOS_STUCK_MS (default 10 min);
//   maxConcurrency (agenda-wide) = CHAOS_CONCURRENCY.
// Retries: Agenda has no retry for interrupted jobs other than lock expiry above (a job that THROWS is only
//   retried if a `backoff` option is configured; none is set here, our job body never throws).
// SIGTERM: agenda.drain(CHAOS_GRACE_MS) -- stops fetching, unlocks jobs locked-but-not-started, waits for running
//   jobs. Running jobs keep their lock on completion they are unlocked normally. If the timeout hits, drain returns
//   {timedOut:true}; Agenda has no way to cancel a running handler, so those jobs are ABANDONED (still locked in
//   Mongo) and only re-run after lockLifetime expires. We print CANCEL for them (they were running) and exit.
import { writeSync } from "node:fs";
import { Agenda } from "agenda";
import { MongoBackend } from "@agendajs/mongo-backend";

const Q = "chaos";
const stuckMs = Number(process.env.CHAOS_STUCK_MS || 10000);
const conc = Number(process.env.CHAOS_CONCURRENCY || 4);
const emit = (kind, id) =>
  writeSync(1, `${kind} ${id} ${process.env.CHAOS_WORKER_ID || ""} ${Date.now()}\n`);

const agenda = new Agenda({
  backend: new MongoBackend({ address: process.env.CHAOS_URL, collection: "agendaJobs" }),
  processEvery: 200, // number = ms; the string "200 milliseconds" parsed as 200 s (human-interval)
  maxConcurrency: conc,
  defaultConcurrency: conc,
  defaultLockLifetime: stuckMs,
});
agenda.on("error", (e) => console.error("agenda error:", e?.message || e));

const running = new Set();
if (process.argv[2] === "work") agenda.define(
  Q,
  async (job) => {
    const { id, workMs } = job.attrs.data;
    running.add(id);
    emit("START", id);
    { const pe = Number(process.env.CHAOS_POISON_EVERY || 0), pid = id;
      if (pe > 1 && pid % pe === pe - 2) { if (process.env.CHAOS_POISON === "crash") process.kill(process.pid, "SIGKILL"); throw new Error("poison job"); } }
    await new Promise((r) => setTimeout(r, workMs));
    emit("END", id);
    running.delete(id);
  },
  { concurrency: conc, lockLifetime: stuckMs, ...(process.env.CHAOS_AGENDA_LOCKLIMIT === "concurrency" ? { lockLimit: conc } : {}) },
);

const [cmd, ...args] = process.argv.slice(2);
if (cmd === "enqueue") {
  const [start, end, workMs] = args.map(Number);
  await agenda.ready; // connect + indexes only; never start(): the enqueuer must not process jobs
  for (let id = start; id < end; id++) await agenda.now(Q, { id, workMs });
  await agenda.stop(true);
  process.exit(0);
} else if (cmd === "work") {
  process.env.CHAOS_WORKER_ID = args[0];
  await agenda.start();
  process.on("SIGTERM", async () => {
    let res = {};
    try { res = await agenda.drain({ timeout: Number(process.env.CHAOS_GRACE_MS || 30000) }); }
    catch (e) { console.error("drain error:", e?.message || e); }
    if (res.timedOut) for (const id of running) emit("CANCEL", id);
    process.exit(0);
  });
} else {
  console.error("usage: adapter enqueue <start> <end> <work_ms> | adapter work <worker_id>");
  process.exit(2);
}
