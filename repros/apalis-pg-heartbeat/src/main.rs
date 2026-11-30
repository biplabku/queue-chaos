// A task longer than orphaned_duration() (300 s with the default Config) is re-run by another
// worker while the first worker is still alive and running it.
//
//   docker run --rm -d --name apalis-hb -e POSTGRES_PASSWORD=postgres -p 55433:5432 postgres:16
//   export DATABASE_URL=postgres://postgres:postgres@localhost:55433/postgres
//   TASKS=12 TASK_SECS=360 cargo run --release -- push
//   cargo run --release -- work A &        # three worker processes, default Config
//   cargo run --release -- work B &
//   cargo run --release -- work C &
//
// Expected: each task starts once. Observed: around t=300 s, tasks still running on one worker
// start again on another.
use apalis::prelude::*;
use serde::{Deserialize, Serialize};
use std::time::{Duration, SystemTime, UNIX_EPOCH};

#[derive(Debug, Clone, Serialize, Deserialize)]
struct Sleep {
    id: u64,
    secs: u64,
}

fn now() -> u64 {
    SystemTime::now().duration_since(UNIX_EPOCH).unwrap().as_secs()
}

async fn handle(t: Sleep) -> Result<(), BoxDynError> {
    let w = std::env::args().nth(2).unwrap_or_default();
    println!("{} worker={w} START task={}", now(), t.id);
    tokio::time::sleep(Duration::from_secs(t.secs)).await;
    println!("{} worker={w} END   task={}", now(), t.id);
    Ok(())
}

#[tokio::main]
async fn main() {
    let args: Vec<String> = std::env::args().collect();
    let url = std::env::var("DATABASE_URL").expect("DATABASE_URL");
    let pool = apalis_postgres::PgPool::connect(&url).await.expect("connect");
    apalis_postgres::PostgresStorage::setup(&pool).await.expect("setup");
    let mut storage = apalis_postgres::PostgresStorage::new(&pool); // default Config
    match args.get(1).map(String::as_str) {
        Some("push") => {
            let secs = std::env::var("TASK_SECS").ok().and_then(|s| s.parse().ok()).unwrap_or(400);
            let n: u64 = std::env::var("TASKS").ok().and_then(|s| s.parse().ok()).unwrap_or(4);
            for id in 0..n {
                storage.push(Sleep { id, secs }).await.expect("push");
            }
        }
        Some("work") => {
            let name = args[2].clone();
            Monitor::new()
                .register(move |_| {
                    WorkerBuilder::new(name.clone())
                        .backend(storage.clone())
                        .concurrency(4)
                        .build(handle)
                })
                .run()
                .await
                .expect("monitor");
        }
        _ => eprintln!("usage: push | work <name>"),
    }
}
