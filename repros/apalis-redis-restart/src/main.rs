//! Minimal repro: a brief Redis restart makes apalis-redis workers exit.
//!   cargo run -- plain     # README setup: WorkerBuilder::...run()
//!   cargo run -- monitor   # Monitor with should_restart(|_, _| true)
//!   cargo run -- monitor-unique  # same, but a new worker name per restart
//!   cargo run -- monitor-beforestart  # same-name restarts, backend.before_start() waits until Redis answers PING
//!   cargo run -- monitor-newconn  # same-name restarts, before_start() blocks until a NEW connection is acquired
//!   cargo run -- monitor-backoff  # same-name restarts, before_start() sleeps with exponential backoff (maintainer's advice)
//! Env: REDIS_URL (default redis://127.0.0.1:6393)
use std::time::Duration;

use apalis::prelude::*;
use apalis_redis::RedisStorage;
use serde::{Deserialize, Serialize};

#[derive(Debug, Clone, Serialize, Deserialize)]
struct Job(u32);

async fn handle(job: Job) -> Result<(), BoxDynError> {
    tokio::time::sleep(Duration::from_millis(500)).await;
    println!("done {}", job.0);
    Ok(())
}

#[tokio::main]
async fn main() {
    let mode = std::env::args().nth(1).unwrap_or_else(|| "plain".into());
    let url = std::env::var("REDIS_URL").unwrap_or_else(|_| "redis://127.0.0.1:6393".into());
    let conn = apalis_redis::connect(url.as_str()).await.expect("connect");

    let mut storage = RedisStorage::new(conn.clone());
    for i in 0..60 {
        storage.push(Job(i)).await.expect("push");
    }
    println!("enqueued 60 jobs; mode={mode}");

    if mode.starts_with("monitor") {
        let unique = mode == "monitor-unique";
        let wait_in_before_start = mode == "monitor-beforestart";
        let new_conn_in_before_start = mode == "monitor-newconn";
        let backoff_in_before_start = mode == "monitor-backoff";
        let url2 = url.clone();
        let res = Monitor::new()
            .register(move |restarts| {
                let name = if unique { format!("repro-worker-{restarts}") } else { "repro-worker".into() };
                let backend = RedisStorage::new(conn.clone());
                // Suggested on #127: wait for the connection in before_start (runs on every restart).
                let url3 = url2.clone();
                let backend = backend.before_start(move |b| {
                    let mut c = b.get_connection().clone();
                    let url = url3.clone();
                    async move {
                        if backoff_in_before_start {
                            // Back off before a restarted worker starts: 100 ms, doubling, capped at 5 s.
                            if restarts > 0 {
                                let ms = (100u64 << (restarts - 1).min(16)).min(5_000);
                                tokio::time::sleep(Duration::from_millis(ms)).await;
                            }
                            return Ok(());
                        }
                        if new_conn_in_before_start {
                            // Block until a brand-new connection is acquired and answers PING.
                            let mut tries = 0u32;
                            loop {
                                if let Ok(mut fresh) = apalis_redis::connect(url.as_str()).await {
                                    if redis::cmd("PING").query_async::<String>(&mut fresh).await.is_ok() {
                                        break;
                                    }
                                }
                                tries += 1;
                                tokio::time::sleep(Duration::from_millis(100)).await;
                            }
                            eprintln!("before_start: new connection acquired after {tries} failed attempts");
                            return Ok(());
                        }
                        if !wait_in_before_start {
                            return Ok(());
                        }
                        let mut tries = 0u32;
                        while redis::cmd("PING").query_async::<String>(&mut c).await.is_err() {
                            tries += 1;
                            tokio::time::sleep(Duration::from_millis(100)).await;
                        }
                        eprintln!("before_start: redis reachable after {tries} failed pings");
                        Ok(())
                    }
                });
                WorkerBuilder::new(name)
                    .backend(backend)
                    .concurrency(2)
                    .build(handle)
            })
            .should_restart(|_, err| {
                eprintln!("worker error, restarting: {err:?}");
                true
            })
            .run()
            .await;
        eprintln!("monitor returned: {res:?}");
    } else {
        let res = WorkerBuilder::new("repro-worker")
            .backend(storage)
            .concurrency(2)
            .build(handle)
            .run()
            .await;
        eprintln!("worker returned: {res:?}");
    }
}
