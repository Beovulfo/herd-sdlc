package main

import (
	"os"
	"testing"
	"time"
)

// BenchmarkPlan times queries on the feed named by $BUS_FEED.
func BenchmarkPlan(b *testing.B) {
	path := os.Getenv("BUS_FEED")
	if path == "" {
		b.Skip("set BUS_FEED to a GTFS directory or zip")
	}
	f, err := Load(path, time.Now())
	if err != nil {
		b.Fatal(err)
	}
	last := int32(len(f.Stops) - 2)
	for _, c := range []struct {
		name string
		to   int32
	}{{"far", last}, {"unreachable", last + 1}} {
		b.Run(c.name, func(b *testing.B) {
			for i := 0; i < b.N; i++ {
				f.Net.Plan([]int32{0}, []int32{c.to}, 6*3600, 180)
			}
		})
	}
}
