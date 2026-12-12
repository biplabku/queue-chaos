# Check for the GoodJob README note (2026-12-11)

run.sh against good_job main 63915bb (4.24.2), RAILS_ENV=production, D=5 (all 4 jobs running when Postgres restarts),
2 processes x 4 threads. advisory: 4/4 jobs started a second time while the first run continued, 3/3 trials.
skiplocked: 0/4 (3 trials). hybrid: 0/4 (2 trials).
