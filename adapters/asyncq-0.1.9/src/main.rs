//! CONTROL: asyncq 0.1.9 (before the 0.2.0 fixes). Used to check that the harness detects known bugs.
//! queue-chaos adapter for asyncq.
//!
//! Protocol (shared by every adapter):
//!   adapter enqueue <start> <end> <work_ms>   enqueue jobs with ids start..end, then exit
//!   adapter work <worker_id>            process jobs forever, printing one line per event:
//!       START <job_id> <worker_id> <unix_ms>
//!       END   <job_id> <worker_id> <unix_ms>
//! Env: CHAOS_BACKEND = redis | postgres, CHAOS_URL, CHAOS_STUCK_MS (default 2000),
//!      CHAOS_CONCURRENCY (default 4).

use std::io::Write;
use std::time::{Duration, SystemTime, UNIX_EPOCH};

use asyncq::{Backend, Job, JobContext, JobResult, Perform, Queue, Worker};
use serde::{Deserialize, Serialize};

#[derive(Job, Serialize, Deserialize)]
#[job(queue = "chaos", retries = 25)]
struct ChaosJob {
    id: u64,
    work_ms: u64,
}

fn emit(kind: &str, id: u64) {
    let wid = std::env::var("CHAOS_WORKER_ID").unwrap_or_default();
    let ms = SystemTime::now().duration_since(UNIX_EPOCH).unwrap().as_millis();
    let mut out = std::io::stdout().lock();
    let _ = writeln!(out, "{kind} {id} {wid} {ms}");
    let _ = out.flush();
}

impl Perform for ChaosJob {
    async fn perform(self, _ctx: JobContext) -> JobResult {
        emit("START", self.id);
        tokio::time::sleep(Duration::from_millis(self.work_ms)).await;
        emit("END", self.id);
        Ok(())
    }
}

fn env_u64(k: &str, d: u64) -> u64 {
    std::env::var(k).ok().and_then(|v| v.parse().ok()).unwrap_or(d)
}

async fn run<B: Backend + 'static>(backend: B, args: &[String]) {
    let queue = Queue::new(backend);
    match args.get(1).map(String::as_str) {
        Some("enqueue") => {
            let start: u64 = args[2].parse().expect("start");
            let end: u64 = args[3].parse().expect("end");
            let work_ms: u64 = args[4].parse().expect("work_ms");
            for id in start..end {
                queue.enqueue(ChaosJob { id, work_ms }).await.expect("enqueue");
            }
        }
        Some("work") => {
            std::env::set_var("CHAOS_WORKER_ID", &args[2]);
            Worker::new(queue)
                .register::<ChaosJob>()
                .queues(["chaos"])
                .concurrency(env_u64("CHAOS_CONCURRENCY", 4) as usize)
                .poll_timeout(Duration::from_millis(200))
                .stuck_timeout(Duration::from_millis(env_u64("CHAOS_STUCK_MS", 2000)))
                .run()
                .await;
        }
        _ => panic!("usage: adapter enqueue <start> <end> <work_ms> | adapter work <worker_id>"),
    }
}

#[tokio::main]
async fn main() {
    let args: Vec<String> = std::env::args().collect();
    let url = std::env::var("CHAOS_URL").expect("CHAOS_URL");
    match std::env::var("CHAOS_BACKEND").as_deref() {
        Ok("postgres") => {
            let b = asyncq_postgres::PostgresBackend::new(&url).await.expect("pg connect");
            b.migrate().await.expect("migrate");
            run(b, &args).await
        }
        _ => run(asyncq_redis::RedisBackend::new(&url).await.expect("redis connect"), &args).await,
    }
}
