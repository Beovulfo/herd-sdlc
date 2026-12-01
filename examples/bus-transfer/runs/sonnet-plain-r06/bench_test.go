package main

import (
	"math/rand"
	"os"
	"runtime"
	"slices"
	"testing"
	"time"
)

// TestSpeed times random queries on a real or generated feed:
//
//	FEED=/path/to/gtfs go test -run Speed -v
func TestSpeed(t *testing.T) {
	path := os.Getenv("FEED")
	if path == "" {
		t.Skip("set FEED to time a feed")
	}
	start := time.Now()
	n, err := Load(path, 180)
	if err != nil {
		t.Fatal(err)
	}
	var m runtime.MemStats
	runtime.GC()
	runtime.ReadMemStats(&m)
	t.Logf("load %.1fs, %d stops, %d patterns, %d MB in use", time.Since(start).Seconds(), len(n.Stops), len(n.Patterns), m.HeapAlloc>>20)

	rng := rand.New(rand.NewSource(1))
	date := time.Date(2026, 12, 1, 0, 0, 0, 0, time.UTC)
	var took []time.Duration
	found, most := 0, 0
	for i := 0; i < 100; i++ {
		from, to := int32(rng.Intn(len(n.Stops))), int32(rng.Intn(len(n.Stops)))
		start = time.Now()
		j := n.Plan([]int32{from}, []int32{to}, date, int32(6+rng.Intn(14))*3600)
		took = append(took, time.Since(start))
		if j != nil {
			found++
			most = max(most, j.Buses())
		}
	}
	slices.Sort(took)
	t.Logf("100 queries: median %v, worst %v; %d found, up to %d buses", took[50], took[99], found, most)
}
