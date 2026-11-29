// CHAOS_POISON_EVERY/CHAOS_POISON: poison-job test (crash kills the executing process; raise throws)
// queue-chaos adapter for Faktory (github.com/contribsys/faktory server 1.10.0, Go client + faktory_worker_go 1.7.0).
// Protocol: see ../../README.md. CHAOS_URL tcp://host:port is mapped to FAKTORY_URL.
// CHAOS_STUCK_MS -> job.ReserveFor (seconds, rounded up). The server clamps reserve_for to a 60 s minimum
//
//	(manager/working.go), so anything below 60000 ms behaves as 60 s; max 86400 s. Default when unset: 1800 s.
//
// Non-default settings: queue "chaos", Retry=25 (also the Faktory default), ReserveFor as above, Manager.Concurrency =
//
//	CHAOS_CONCURRENCY, Manager.ShutdownTimeout = CHAOS_GRACE_MS (default 25 s), Logger replaced by a stderr/warn-only
//	one (the library's default logger writes to STDOUT). The retry delay (~15 s + count^4 + jitter) is fixed by the
//	server and NOT configurable, so FAILed jobs retry after >= ~15 s.
//
// SIGTERM/SIGINT: faktory_worker_go's own handler calls Terminate: stop fetching, wait for running jobs; after
//
//	ShutdownTimeout the job ctx is cancelled (CANCEL printed, handler returns ctx.Err()), the library then FAILs the
//	job on the server (-> retry scheduled with the delay above, not left reserved) and exits 0.
package main

import (
	"context"
	"fmt"
	"log"
	"os"
	"strconv"
	"syscall"
	"time"

	faktory "github.com/contribsys/faktory/client"
	worker "github.com/contribsys/faktory_worker_go"
)

type warnLog struct{ l *log.Logger }

func (w warnLog) Debug(v ...interface{})            {}
func (w warnLog) Debugf(f string, a ...interface{}) {}
func (w warnLog) Info(v ...interface{})             {}
func (w warnLog) Infof(f string, a ...interface{})  {}
func (w warnLog) Warn(v ...interface{})             { w.l.Println(v...) }
func (w warnLog) Warnf(f string, a ...interface{})  { w.l.Printf(f, a...) }
func (w warnLog) Error(v ...interface{})            { w.l.Println(v...) }
func (w warnLog) Errorf(f string, a ...interface{}) { w.l.Printf(f, a...) }
func (w warnLog) Fatal(v ...interface{})            { w.l.Fatalln(v...) }
func (w warnLog) Fatalf(f string, a ...interface{}) { w.l.Fatalf(f, a...) }

func envInt(k string, d int) int {
	if v, err := strconv.Atoi(os.Getenv(k)); err == nil {
		return v
	}
	return d
}

func argInt(i int) int {
	n, err := strconv.Atoi(os.Args[i])
	if err != nil {
		log.Fatalf("bad arg %d: %v", i, err)
	}
	return n
}

func main() {
	if u := os.Getenv("CHAOS_URL"); u != "" {
		os.Setenv("FAKTORY_URL", u)
	}
	if len(os.Args) < 2 {
		log.Fatal("usage: adapter enqueue <start> <end> <work_ms> | adapter work <worker_id>")
	}
	switch os.Args[1] {
	case "enqueue":
		if len(os.Args) < 5 {
			log.Fatal("usage: adapter enqueue <start> <end> <work_ms>")
		}
		start, end, ms := argInt(2), argInt(3), argInt(4)
		c, err := faktory.Open()
		if err != nil {
			log.Fatal(err)
		}
		defer c.Close()
		retry := 25
		for i := start; i < end; i++ {
			j := faktory.NewJob("chaos", i, ms)
			j.Queue = "chaos"
			j.Retry = &retry
			if s := envInt("CHAOS_STUCK_MS", 0); s > 0 {
				j.ReserveFor = (s + 999) / 1000
			}
			if err := c.Push(j); err != nil {
				log.Fatalf("enqueue %d: %v", i, err)
			}
		}
	case "work":
		wid := os.Args[2]
		mgr := worker.NewManager()
		mgr.Logger = warnLog{log.New(os.Stderr, "", log.LstdFlags)}
		mgr.Concurrency = envInt("CHAOS_CONCURRENCY", 4)
		mgr.ShutdownTimeout = time.Duration(envInt("CHAOS_GRACE_MS", 8000)) * time.Millisecond
		mgr.ProcessStrictPriorityQueues("chaos")
		mgr.Register("chaos", func(ctx context.Context, args ...interface{}) error {
			id, ms := int(args[0].(float64)), int(args[1].(float64))
			emit("START", id, wid)
			if pe, _ := strconv.Atoi(os.Getenv("CHAOS_POISON_EVERY")); pe > 1 && id%pe == pe-2 {
				if os.Getenv("CHAOS_POISON") == "crash" {
					syscall.Kill(os.Getpid(), syscall.SIGKILL)
				}
				return fmt.Errorf("poison job")
			}
			select {
			case <-time.After(time.Duration(ms) * time.Millisecond):
				emit("END", id, wid)
				return nil
			case <-ctx.Done():
				emit("CANCEL", id, wid)
				return ctx.Err()
			}
		})
		if err := mgr.Run(); err != nil {
			log.Fatal(err)
		}
	default:
		log.Fatal("usage: adapter enqueue <start> <end> <work_ms> | adapter work <worker_id>")
	}
}

func emit(kind string, id int, wid string) {
	os.Stdout.WriteString(fmt.Sprintf("%s %d %s %d\n", kind, id, wid, time.Now().UnixMilli()))
}
