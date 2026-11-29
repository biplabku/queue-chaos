// CHAOS_POISON_EVERY/CHAOS_POISON: poison-job test (crash kills the executing process; raise throws)
// queue-chaos adapter for River (github.com/riverqueue/river, Postgres). Protocol: see ../../README.md.
// CHAOS_STUCK_MS -> JobTimeout and RescueStuckJobsAfter (River's rescuer re-schedules jobs whose worker vanished).
// Only other non-default setting: a 1 s retry policy (default is exponential) so runs drain.
// SIGTERM: Client.Stop (soft: finish running jobs) with a CHAOS_GRACE_MS budget, then StopAndCancel
// (running jobs' contexts are cancelled -> logged as CANCEL, job errors -> River retries it).
package main

import (
	"context"
	"fmt"
	"log"
	"os"
	"os/signal"
	"strconv"
	"syscall"
	"time"

	"github.com/jackc/pgx/v5/pgxpool"
	"github.com/riverqueue/river"
	"github.com/riverqueue/river/riverdriver/riverpgxv5"
	"github.com/riverqueue/river/rivermigrate"
	"github.com/riverqueue/river/rivertype"
)

type ChaosArgs struct {
	ID int `json:"id"`
	Ms int `json:"ms"`
}

func (ChaosArgs) Kind() string { return "chaos" }

type ChaosWorker struct{ river.WorkerDefaults[ChaosArgs] }

func emit(kind string, id int) {
	fmt.Fprintf(os.Stdout, "%s %d %s %d\n", kind, id, os.Getenv("CHAOS_WORKER_ID"), time.Now().UnixMilli())
}

func (w *ChaosWorker) Work(ctx context.Context, j *river.Job[ChaosArgs]) error {
	emit("START", j.Args.ID)
	if pe, _ := strconv.Atoi(os.Getenv("CHAOS_POISON_EVERY")); pe > 1 && j.Args.ID%pe == pe-2 {
		if os.Getenv("CHAOS_POISON") == "crash" {
			syscall.Kill(os.Getpid(), syscall.SIGKILL)
		}
		return fmt.Errorf("poison job")
	}
	select {
	case <-time.After(time.Duration(j.Args.Ms) * time.Millisecond):
		emit("END", j.Args.ID)
		return nil
	case <-ctx.Done():
		emit("CANCEL", j.Args.ID)
		return ctx.Err()
	}
}

type fixedRetry struct{}

func (fixedRetry) NextRetry(*rivertype.JobRow) time.Time { return time.Now().Add(time.Second) }

// migrate runs River's schema migrations; concurrent callers can conflict, so retry.
func migrate(ctx context.Context, drv *riverpgxv5.Driver) {
	m, err := rivermigrate.New(drv, nil)
	if err != nil {
		log.Fatal(err)
	}
	for i := 0; ; i++ {
		if _, err = m.Migrate(ctx, rivermigrate.DirectionUp, nil); err == nil || i == 20 {
			break
		}
		time.Sleep(time.Duration(100+i*50) * time.Millisecond)
	}
	if err != nil {
		log.Fatal(err)
	}
}

func envInt(k string, d int) int {
	if v, err := strconv.Atoi(os.Getenv(k)); err == nil {
		return v
	}
	return d
}

func main() {
	if len(os.Args) < 2 {
		log.Fatal("usage: adapter enqueue <start> <end> <work_ms> | adapter work <worker_id>")
	}
	ctx := context.Background()
	pool, err := pgxpool.New(ctx, os.Getenv("CHAOS_URL"))
	if err != nil {
		log.Fatal(err)
	}
	defer pool.Close()
	drv := riverpgxv5.New(pool)
	switch os.Args[1] {
	case "enqueue":
		migrate(ctx, drv)
		start, _ := strconv.Atoi(os.Args[2])
		end, _ := strconv.Atoi(os.Args[3])
		ms, _ := strconv.Atoi(os.Args[4])
		c, err := river.NewClient(drv, &river.Config{})
		if err != nil {
			log.Fatal(err)
		}
		var ps []river.InsertManyParams
		for i := start; i < end; i++ {
			ps = append(ps, river.InsertManyParams{Args: ChaosArgs{i, ms}, InsertOpts: &river.InsertOpts{MaxAttempts: 25}})
		}
		if _, err := c.InsertMany(ctx, ps); err != nil {
			log.Fatal(err)
		}
	case "work":
		migrate(ctx, drv) // workers may start before the first enqueue (--rate)
		os.Setenv("CHAOS_WORKER_ID", os.Args[2])
		stuck := time.Duration(envInt("CHAOS_STUCK_MS", 10000)) * time.Millisecond
		workers := river.NewWorkers()
		river.AddWorker(workers, &ChaosWorker{})
		c, err := river.NewClient(drv, &river.Config{
			Queues:               map[string]river.QueueConfig{river.QueueDefault: {MaxWorkers: envInt("CHAOS_CONCURRENCY", 4)}},
			Workers:              workers,
			JobTimeout:           stuck,
			RescueStuckJobsAfter: stuck,
			RetryPolicy:          fixedRetry{},
		})
		if err != nil {
			log.Fatal(err)
		}
		if err := c.Start(ctx); err != nil {
			log.Fatal(err)
		}
		sig := make(chan os.Signal, 1)
		signal.Notify(sig, syscall.SIGTERM, syscall.SIGINT)
		<-sig
		grace := time.Duration(envInt("CHAOS_GRACE_MS", 10000)) * time.Millisecond
		sctx, cancel := context.WithTimeout(ctx, grace)
		defer cancel()
		if err := c.Stop(sctx); err != nil {
			hctx, hcancel := context.WithTimeout(ctx, 2*time.Second)
			defer hcancel()
			_ = c.StopAndCancel(hctx)
		}
	default:
		log.Fatal("usage: adapter enqueue <start> <end> <work_ms> | adapter work <worker_id>")
	}
}
