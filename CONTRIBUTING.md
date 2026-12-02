# Contributing to queue-chaos

Thanks for helping. Bug fixes, new adapters, new faults and doc fixes are all welcome.

## Getting set up

You need Docker and Python 3.8+. The orchestrator uses only the standard library.

```bash
git clone https://github.com/biplabku/queue-chaos && cd queue-chaos
pip install -e .

# the same check CI runs: RQ under worker kills
python3 -m venv adapters/rq/.venv && adapters/rq/.venv/bin/pip install rq==3.0.1 redis==8.2.0
queue-chaos --adapter adapters/rq/adapter --backend redis --fault kill --seed 1 \
  --workers 6 --concurrency 1 --stuck-ms 10000 --drain 150 --supervise
```

A clean run exits `0`. Run it before and after your change.

## Adding an adapter

Follow [docs/QUICKSTART.md](docs/QUICKSTART.md). An adapter is a small program in `adapters/<queue>/` that starts
workers and logs job events. Pick the existing adapter closest to yours (same language or broker) and copy its layout.

In the PR, include:
- the queue version and its settings (pin exact versions)
- a baseline run (`--fault none`) with 0 lost, 0 concurrent
- at least one fault run, and its output line

## Reporting results and bugs

queue-chaos makes claims about other people's software, so be careful with them:

- **Show the data.** Every claim in FINDINGS.md has a date, the exact settings and the raw data (or how to regenerate it).
- **Rule out the harness first.** Many apparent findings turn out to be config mistakes or checker bugs. Retry with a
  fresh setup and the current checker before calling something a queue bug.
- **Keep retractions.** If a result turns out to be wrong, mark it as retracted in FINDINGS.md instead of deleting it.
- **Report upstream first.** A bug goes in the README table only after it has been reported to the project's
  maintainers, with a link. Be polite and give a minimal repro, ideally under `repros/`.

Found a bug in a queue with queue-chaos? Open an issue here with the upstream link and I'll add it to the table.

## Pull requests

- Keep each PR to one change. Open an issue first for anything big (new fault type, checker rules).
- Don't change checker rules quietly: results are stamped with a checker version, so bump it and note it in FINDINGS.md.
- Don't commit `results*/` directories or `.venv`; attach archives under `data/` only when a FINDINGS.md entry needs them.

I review in my spare time, usually within a week.

## License

By contributing, you agree that your contribution is dual-licensed under MIT and Apache-2.0, the same as the project.

## Code of conduct

This project follows the [Contributor Covenant](CODE_OF_CONDUCT.md).
