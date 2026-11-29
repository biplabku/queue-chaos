// CHAOS_POISON_EVERY/CHAOS_POISON: poison-job test (crash kills the executing process; raise throws)
// queue-chaos adapter for Asynq (github.com/hibiken/asynq, Redis). Protocol: see ../../README.md.
// Asynq keeps active tasks under a fixed 30 s lease; a recoverer (about once a minute) moves expired
// ones to retry, so CHAOS_STUCK_MS has no equivalent and is ignored. RetryDelayFunc is set to 1 s
// (default is 15 s+ exponential) only so that runs drain in reasonable time; this is the one
// non-default setting. SIGTERM: Asynq's own shutdown with ShutdownTimeout = CHAOS_GRACE_MS; tasks
// still running at the deadline see ctx cancelled (logged as CANCEL) and Asynq requeues them.
package main

import (
	"context"
	"encoding/json"
	"fmt"
	"log"
	"net/url"
	"os"
	"strconv"
	"syscall"
	"time"

	"github.com/hibiken/asynq"
)

type payload struct {
	ID int `json:"id"`
	Ms int `json:"ms"`
}

func emit(kind string, id int) {
	fmt.Fprintf(os.Stdout, "%s %d %s %d\n", kind, id, os.Getenv("CHAOS_WORKER_ID"), time.Now().UnixMilli())
}

func envInt(k string, d int) int {
	if v, err := strconv.Atoi(os.Getenv(k)); err == nil {
		return v
	}
	return d
}

func main() {
	u, err := url.Parse(os.Getenv("CHAOS_URL"))
	if err != nil {
		log.Fatal(err)
	}
	redis := asynq.RedisClientOpt{Addr: u.Host}
	if len(os.Args) < 2 {
		log.Fatal("usage: adapter enqueue <start> <end> <work_ms> | adapter work <worker_id>")
	}
	switch os.Args[1] {
	case "enqueue":
		start, _ := strconv.Atoi(os.Args[2])
		end, _ := strconv.Atoi(os.Args[3])
		ms, _ := strconv.Atoi(os.Args[4])
		c := asynq.NewClient(redis)
		defer c.Close()
		for i := start; i < end; i++ {
			b, _ := json.Marshal(payload{i, ms})
			if _, err := c.Enqueue(asynq.NewTask("chaos", b), asynq.Queue("chaos"), asynq.MaxRetry(25)); err != nil {
				log.Fatalf("enqueue %d: %v", i, err)
			}
		}
	case "work":
		os.Setenv("CHAOS_WORKER_ID", os.Args[2])
		srv := asynq.NewServer(redis, asynq.Config{
			Concurrency:     envInt("CHAOS_CONCURRENCY", 4),
			Queues:          map[string]int{"chaos": 1},
			ShutdownTimeout: time.Duration(envInt("CHAOS_GRACE_MS", 8000)) * time.Millisecond,
			RetryDelayFunc:  func(int, error, *asynq.Task) time.Duration { return time.Second },
			LogLevel:        asynq.WarnLevel,
		})
		h := func(ctx context.Context, t *asynq.Task) error {
			var p payload
			if err := json.Unmarshal(t.Payload(), &p); err != nil {
				return err
			}
			emit("START", p.ID)
			if pe, _ := strconv.Atoi(os.Getenv("CHAOS_POISON_EVERY")); pe > 1 && p.ID%pe == pe-2 {
				if os.Getenv("CHAOS_POISON") == "crash" {
					syscall.Kill(os.Getpid(), syscall.SIGKILL)
				}
				return fmt.Errorf("poison job")
			}
			select {
			case <-time.After(time.Duration(p.Ms) * time.Millisecond):
				emit("END", p.ID)
				return nil
			case <-ctx.Done():
				emit("CANCEL", p.ID)
				return ctx.Err()
			}
		}
		if err := srv.Run(asynq.HandlerFunc(h)); err != nil {
			log.Fatal(err)
		}
	default:
		log.Fatal("usage: adapter enqueue <start> <end> <work_ms> | adapter work <worker_id>")
	}
}
