// CHAOS_POISON_EVERY/CHAOS_POISON: poison-job test (crash kills the executing process; raise throws) (apalis: abort() kills the whole worker process)
//! queue-chaos adapter for apalis 1.2 (Redis and Postgres backends).
//! Same protocol as the asyncq adapter; see ../../README.md.
//!
//! apalis detects dead workers per worker (not per job): a worker is orphaned
//! after heartbeat_interval × missed_heartbeats. We map CHAOS_STUCK_MS onto that
//! (interval = stuck/2, missed = 2) so both queues get the same failure budget.

use std::io::Write;
use std::time::{Duration, SystemTime, UNIX_EPOCH};

use apalis::prelude::*;
use serde::{Deserialize, Serialize};

#[derive(Debug, Clone, Serialize, Deserialize)]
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

/// Emits CANCEL if the job's future is dropped before END (shutdown/cancellation mid-job).
struct CancelGuard(u64, bool);
impl Drop for CancelGuard {
    fn drop(&mut self) {
        if !self.1 {
            emit("CANCEL", self.0);
        }
    }
}

async fn handle(job: ChaosJob) -> Result<(), BoxDynError> {
    emit("START", job.id);
    if let Some(pe) = std::env::var("CHAOS_POISON_EVERY").ok().and_then(|v| v.parse::<u64>().ok()) {
        if pe > 1 && (job.id as u64) % pe == pe - 2 {
            if std::env::var("CHAOS_POISON").as_deref() == Ok("crash") {
                std::process::abort();
            }
            return Err("poison job".into());
        }
    }
    let mut guard = CancelGuard(job.id, false);
    tokio::time::sleep(Duration::from_millis(job.work_ms)).await;
    guard.1 = true;
    emit("END", job.id);
    Ok(())
}

/// SIGTERM -> apalis graceful shutdown (Monitor::run_with_signal + shutdown_timeout).
async fn sigterm() -> std::io::Result<()> {
    tokio::signal::unix::signal(tokio::signal::unix::SignalKind::terminate())?
        .recv()
        .await;
    Ok(())
}

fn grace() -> Duration {
    Duration::from_millis(env_u64("CHAOS_GRACE_MS", 1000))
}

fn env_u64(k: &str, d: u64) -> u64 {
    std::env::var(k).ok().and_then(|v| v.parse().ok()).unwrap_or(d)
}

fn heartbeat() -> Duration {
    Duration::from_millis(env_u64("CHAOS_STUCK_MS", 2000) / 2)
}

#[tokio::main]
async fn main() {
    let args: Vec<String> = std::env::args().collect();
    let url = std::env::var("CHAOS_URL").expect("CHAOS_URL");
    let concurrency = env_u64("CHAOS_CONCURRENCY", 4) as usize;
    let cmd = args.get(1).map(String::as_str);
    if cmd == Some("work") {
        std::env::set_var("CHAOS_WORKER_ID", &args[2]);
    }
    let jobs = || {
        let start: u64 = args[2].parse().expect("start");
        let end: u64 = args[3].parse().expect("end");
        let work_ms: u64 = args[4].parse().expect("work_ms");
        (start..end).map(move |id| ChaosJob { id, work_ms })
    };

    match std::env::var("CHAOS_BACKEND").as_deref() {
        Ok("postgres") => {
            let pool = apalis_postgres::PgPool::connect(&url).await.expect("pg connect");
            apalis_postgres::PostgresStorage::setup(&pool).await.expect("setup");
            let cfg = apalis_postgres::Config::default()
                .heartbeat_interval(heartbeat())
                .missed_heartbeats(env_u64("CHAOS_MISSED", 2) as usize);
            let mut storage = apalis_postgres::PostgresStorage::new(&pool).with_config(cfg);
            match cmd {
                Some("enqueue") => {
                    for j in jobs() {
                        storage.push(j).await.expect("push");
                    }
                }
                Some("work") => {
                    let name = args[2].clone();
                    let res = Monitor::new()
                        .shutdown_timeout(grace())
                        .register(move |_| {
                            WorkerBuilder::new(name.clone())
                                .backend(storage.clone())
                                .concurrency(concurrency)
                                .build(handle)
                        })
                        .run_with_signal(sigterm())
                        .await;
                    if let Err(e) = res {
                        eprintln!("worker exited with error: {e:?}");
                        std::process::exit(1);
                    }
                    eprintln!("monitor returned Ok");
                }
                _ => panic!("usage"),
            }
        }
        _ => {
            let conn = apalis_redis::connect(url.as_str()).await.expect("redis connect");
            let cfg = apalis_redis::Config::default()
                .heartbeat_interval(heartbeat())
                .missed_heartbeats(env_u64("CHAOS_MISSED", 2) as usize);
            let mut storage = apalis_redis::RedisStorage::new(conn).with_config(cfg);
            match cmd {
                Some("enqueue") => {
                    for j in jobs() {
                        storage.push(j).await.expect("push");
                    }
                }
                Some("work") => {
                    let name = args[2].clone();
                    let res = Monitor::new()
                        .shutdown_timeout(grace())
                        .register(move |_| {
                            WorkerBuilder::new(name.clone())
                                .backend(storage.clone())
                                .concurrency(concurrency)
                                .build(handle)
                        })
                        .run_with_signal(sigterm())
                        .await;
                    if let Err(e) = res {
                        eprintln!("worker exited with error: {e:?}");
                        std::process::exit(1);
                    }
                    eprintln!("monitor returned Ok");
                }
                _ => panic!("usage"),
            }
        }
    }
}
