# apalis-postgres: worker exits on a brief Postgres restart (intermittent)

From the repo root (needs Docker and Rust): `repros/apalis-postgres-restart/run.sh 3 4`
(restart Postgres 3 s after the worker starts, 4 trials). Here: 2/4 trials exited with
`PollNextError(Database(Io(ConnectionReset)))`; in the v0.2 matrix, 7/10 broker-restart runs had worker exits.
Whether it exits depends on whether a fetch/heartbeat query is in flight when the connection drops.
