# queue-chaos

Fault-injection checker for background job queues. It runs real worker processes, injects
faults, and checks each job's execution history for delivery-guarantee violations.

Status: **v0, experimental** — interfaces and output format may change.
Adapters: asyncq (Redis, Postgres), apalis 1.2 (Redis, Postgres), Celery 5.4 (Redis).
Needs Docker and Python 3 (orchestrator uses only the standard library).

## Faults
| `--fault` | What happens |
|---|---|
| `none` | baseline; must report zero problems |
| `kill` | SIGKILL a random worker every `--fault-every` s, then restart it |
| `pause` | SIGSTOP a worker for `--pause-s` (longer than the stuck timeout), then SIGCONT |
| `broker-restart` | `docker restart` the Redis/Postgres container |

## What is checked (per job)
| Result | Meaning | Failure? |
|---|---|---|
| `lost` | never completed | yes |
| `concurrent` | two executions overlapped while both workers were alive | yes |
| `dup_complete` | completed more than once (sequentially) | allowed under at-least-once; reported |
| `redelivered` | re-run after its worker was killed | expected |

## Run
```bash
cargo build --release --manifest-path adapters/asyncq/Cargo.toml
# Celery: python3 -m venv adapters/celery/.venv && adapters/celery/.venv/bin/pip install -r adapters/celery/requirements.txt
python3 chaos.py --adapter adapters/asyncq/target/release/chaos-adapter-asyncq --backend redis --fault kill --seed 1
```
Each run writes `results/<tag>.events.tsv` (raw timeline) and `results/<tag>.json` (config + verdict).

Full study: `./run_matrix.sh 10 results` (same settings for every queue), then `python3 report.py` for a
per-queue table with 95% confidence intervals. Results are stamped with a checker version and never pooled across versions.

## Adapter protocol (to add another queue)
A binary that reads `CHAOS_BACKEND`, `CHAOS_URL`, `CHAOS_STUCK_MS`, `CHAOS_CONCURRENCY` and supports:
- `enqueue <start> <end> <work_ms>`: enqueue jobs with ids `start..end`, then exit
- `work <worker_id>`: process forever; print `START <id> <worker_id> <unix_ms>` and `END ...` per job, flushed

## Findings
See [FINDINGS.md](FINDINGS.md) — dated, with retracted results kept visible.

## How to cite
If queue-chaos helped you find a bug or you use it in a paper, please cite it (GitHub's "Cite this repository"
button, or `CITATION.cff`). Found a bug with it? Opening an issue here with the upstream link helps me keep track.

## License
MIT or Apache-2.0, at your option.
