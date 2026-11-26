# apalis-redis: worker exits on a brief Redis restart

Standalone reproduction (apalis 1.2.0, apalis-redis 1.2.0). Needs Docker and Rust.

```sh
./run.sh plain                 # README setup: worker run() returns Err(broken pipe)
WAIT=120 ./run.sh monitor      # Monitor + should_restart: restart loop until register threshold passes
WAIT=360 ./run.sh monitor-unique  # workaround: new worker name per restart
```
