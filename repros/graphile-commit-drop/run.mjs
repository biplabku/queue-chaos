// commit-then-drop test for graphile-worker 0.18.0 + qc retry patch (graphile/worker#662 follow-up).
// A TCP proxy lets each job's FIRST failJob write reach Postgres and commit, then drops the connection
// before the reply reaches the worker. withRetries (patched) replays the write. A trigger logs every
// failJob write with the row state it hit, so a replay that lands on a re-locked job is visible.
// Usage: node run.mjs <jobs> <attempt2WorkMs> <concurrency>
import net from "node:net";
import pg from "pg";
import { run, makeWorkerUtils, runMigrations, Logger } from "graphile-worker";
const [JOBS, WORK2, CONC] = process.argv.slice(2).map(Number);
const PG = 55432, PROXY = 55433, DB = `cd_${Date.now()}`;
const admin = new pg.Client({ connectionString: `postgres://postgres:pw@127.0.0.1:${PG}/postgres` });
await admin.connect(); await admin.query(`create database ${DB}`); await admin.end();
const direct = `postgres://postgres:pw@127.0.0.1:${PG}/${DB}`, proxied = `postgres://postgres:pw@127.0.0.1:${PROXY}/${DB}`;
const logger = new Logger(() => (level, msg) => { if (level === "error") console.error("gw error:", msg.slice(0, 160)); });
await runMigrations({ connectionString: direct, logger });
const c = new pg.Client({ connectionString: direct }); await c.connect();
await c.query(`create table fail_log(id serial, job_id bigint, err text, old_locked_by text, old_attempts int, at timestamptz default clock_timestamp());
create function log_fail() returns trigger language plpgsql as $$ begin
  if new.last_error is distinct from old.last_error or (old.locked_by is not null and new.locked_by is null and new.last_error is not null) then
    insert into fail_log(job_id, err, old_locked_by, old_attempts) values (old.id, new.last_error, old.locked_by, old.attempts); end if;
  return new; end $$;
create trigger t_log_fail before update on graphile_worker._private_jobs for each row execute function log_fail();`);

// --- proxy: arm when the client sends a failJob statement; drop on the next server reply.
let drops = 0; const droppedJobs = new Set();
const srv = net.createServer((cli) => {
  const up = net.connect(PG, "127.0.0.1"); let armed = false, failStmt = new Set();
  cli.on("data", (b) => {
    const s = b.toString("latin1");
    if (s.includes("last_error") ) { // Parse/Query carrying failJob SQL
      const m = s.match(/P\x00\x00..([^\x00]*)\x00[^\x00]*last_error/s); if (m && m[1]) failStmt.add(m[1]);
      const id = s.match(/"jobId":"?(\d+)/); armFor(id && id[1]);
    } else if (b[0] === 0x42 /*Bind*/ ) { for (const n of failStmt) if (n && s.includes(n + "\x00")) { const id = s.match(/"jobId":"?(\d+)/); armFor(id && id[1]); } }
    up.write(b);
    function armFor(jobId) { if (!process.env.NODROP && jobId && !droppedJobs.has(jobId)) { droppedJobs.add(jobId); armed = true; } }
  });
  up.on("data", (b) => { if (armed) { drops++; armed = false; up.destroy(); cli.destroy(); return; } cli.write(b); });
  up.on("error", () => cli.destroy()); cli.on("error", () => up.destroy());
  up.on("close", () => cli.destroy()); cli.on("close", () => up.destroy());
});
await new Promise((r) => srv.listen(PROXY, "127.0.0.1", r));

const starts = []; const t0 = Date.now();
const utils = await makeWorkerUtils({ connectionString: direct, logger });
for (let i = 0; i < JOBS; i++) await utils.addJob("t", { i }, { maxAttempts: 5 });
const running = new Map(); let overlaps = 0;
const runner = await run({ connectionString: proxied, logger, concurrency: CONC, pollInterval: 200, noHandleSignals: true,
  taskList: { t: async (p, h) => {
    const a = h.job.attempts; starts.push([p.i, a, Date.now() - t0]);
    running.set(p.i, (running.get(p.i) || 0) + 1); if (running.get(p.i) > 1) overlaps++;
    try { if (a === 1) throw new Error(`fail a1`); await new Promise((r) => setTimeout(r, WORK2)); }
    finally { running.set(p.i, running.get(p.i) - 1); }
  } } });
let exited = false; runner.promise.then(() => {}, (e) => { exited = true; console.error("runner died:", e.message); });
for (let i = 0; i < 120; i++) { const { rows } = await c.query(`select count(*)::int n from graphile_worker._private_jobs`); if (!rows[0].n || exited) break; await new Promise((r) => setTimeout(r, 1000)); }
await new Promise((r) => setTimeout(r, 5000)); // let any late replays land
const log = (await c.query(`select job_id, err, old_locked_by is not null as was_locked, old_attempts from fail_log order by id`)).rows;
const left = (await c.query(`select id, attempts, last_error, locked_by from graphile_worker._private_jobs`)).rows;
const a1 = log.filter((r) => r.err === "fail a1");
const replayOnRelocked = a1.filter((r) => r.was_locked && r.old_attempts >= 2).length;
const perJob = {}; for (const [i] of starts) perJob[i] = (perJob[i] || 0) + 1;
const res = { jobs: JOBS, work2Ms: WORK2, conc: CONC, drops, runnerExited: exited,
  a1Writes: a1.length, staleReplayHitRelockedAttempt: replayOnRelocked,
  jobsStartedMoreThan2: Object.values(perJob).filter((n) => n > 2).length, overlappingRuns: overlaps,
  leftInQueue: left.length, leftSample: left.slice(0, 3) };
console.log(JSON.stringify(res)); if (process.env.TRACE) for (const k of Object.keys(perJob).filter((k) => perJob[k] > 2).slice(0, 3)) console.log("job", k, JSON.stringify(starts.filter((s) => String(s[0]) === k)));
await runner.stop().catch(() => {}); await utils.release(); await c.end(); srv.close(); process.exit(0);
