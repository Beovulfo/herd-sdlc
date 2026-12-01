package planner_test

import (
	"os"
	"testing"

	"busplanner/internal/gtfs"
	"busplanner/internal/planner"
	"busplanner/internal/timetable"
)

// BenchmarkPlanLargeFeed times warm queries on a real feed. Set GTFS_DIR,
// GTFS_FROM and GTFS_TO (stop names or ids) to run it, e.g.
//
//	GTFS_DIR=./big GTFS_FROM="Street 1/0" GTFS_TO="Street 98/97" go test -bench Large ./internal/planner
func BenchmarkPlanLargeFeed(b *testing.B) {
	dir := os.Getenv("GTFS_DIR")
	if dir == "" {
		b.Skip("set GTFS_DIR to run")
	}
	f, _, err := gtfs.Load(dir)
	if err != nil {
		b.Fatal(err)
	}
	ix := timetable.NewIndex(f)
	from, err := ix.Resolve(os.Getenv("GTFS_FROM"))
	if err != nil {
		b.Fatal(err)
	}
	to, err := ix.Resolve(os.Getenv("GTFS_TO"))
	if err != nil {
		b.Fatal(err)
	}
	// A Saturday, so the weekend routes run as well.
	depart := gtfs.ServiceDayStart(20261205, f.Location) + 8*3600 + 30*60
	req := planner.Request{From: from, To: to, Depart: depart, MinChange: 180, Horizon: 24 * 3600}
	if _, err := planner.Plan(ix, req); err != nil { // builds the day indexes once
		b.Fatal(err)
	}
	b.ResetTimer()
	for i := 0; i < b.N; i++ {
		if _, err := planner.Plan(ix, req); err != nil {
			b.Fatal(err)
		}
	}
}
