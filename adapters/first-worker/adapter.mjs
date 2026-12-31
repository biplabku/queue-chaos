// First Worker's PostgreSQL queue has a fixed five-minute lease and three claims.
// npm ci --prefix adapters/first-worker --ignore-scripts
// CHAOS_STUCK_MS cannot change that lease. Use --backend postgres --stuck-ms 300000
// and allow a full lease to drain after a kill.
import { readFileSync, writeSync } from "node:fs";
import { setTimeout as sleep } from "node:timers/promises";
import { Pool } from "pg";
import { submit, workOne } from "@primitivesystemsdev/first-worker/examples/postgres-worker/queue.mjs";

const [cmd, ...args] = process.argv.slice(2);
const { CHAOS_URL, CHAOS_CONCURRENCY, CHAOS_GRACE_MS } = process.env;
if (!CHAOS_URL) throw new Error("Set CHAOS_URL to the disposable Postgres database.");
const concurrency = Number(CHAOS_CONCURRENCY || 1);
const pool = new Pool({ connectionString: CHAOS_URL, max: concurrency });

async function installed() {
  const { rows } = await pool.query("SELECT to_regclass('primitive_reports.jobs') AS jobs");
  return rows[0].jobs !== null;
}

async function enqueue(start, end, workMs) {
  // One producer per run. A retry, a second range or a rate batch reuses the schema.
  if (!(await installed())) {
    const url = import.meta.resolve("@primitivesystemsdev/first-worker/examples/postgres-worker/schema.sql");
    await pool.query(readFileSync(new URL(url), "utf8"));
  }
  for (let id = start; id < end; id++) {
    const job = { owner: "chaos", id: String(id), input: { id, workMs } };
    const { status } = await submit(pool, job);
    if (status !== "pending" && status !== "succeeded") throw new Error(`Job ${id}: ${status}`);
  }
}

async function work(worker) {
  let stopping = false;
  process.once("SIGTERM", () => {
    stopping = true;
    // Finish in-flight jobs within the grace period or leave their leases to expire.
    setTimeout(() => process.exit(0), Number(CHAOS_GRACE_MS || 1000)).unref();
  });
  const emit = (kind, id) => writeSync(1, `${kind} ${id} ${worker} ${Date.now()}\n`);
  async function calculate({ id, workMs }) {
    emit("START", id);
    const every = Number(process.env.CHAOS_POISON_EVERY || 0);
    if (every > 1 && id % every === every - 2) {
      if (process.env.CHAOS_POISON === "crash") process.exit(1);
      throw new Error("poison job");
    }
    await sleep(workMs);
    // Log the end of the work, before the queue commits the result.
    emit("END", id);
    return id;
  }

  // With --rate, the harness starts workers before the first enqueue.
  while (!stopping && !(await installed())) await sleep(100);
  async function consume() {
    while (!stopping) {
      const { status } = await workOne(pool, calculate);
      if (status === "idle") await sleep(250);
    }
  }
  await Promise.all(Array.from({ length: concurrency }, consume));
}

try {
  if (cmd === "enqueue") await enqueue(...args.map(Number));
  else if (cmd === "work") await work(args[0]);
  else throw new Error("usage: adapter enqueue <start> <end> <work_ms> | adapter work <worker_id>");
} finally {
  await pool.end();
}
