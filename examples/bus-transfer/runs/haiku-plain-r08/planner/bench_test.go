package planner

import (
	"fmt"
	"math/rand"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"
)

// writeGridFeed writes a synthetic city: a size x size grid of stops about
// 220 m apart, with `lines` straight lines per axis. Each line runs both ways
// every 10 minutes from 05:30 to 23:30, 90 s per stop, all week.
func writeGridFeed(t testing.TB, dir string, size, lines int) {
	t.Helper()
	var stops, routes, trips, stopTimes strings.Builder
	stops.WriteString("stop_id,stop_name,stop_lat,stop_lon\n")
	for r := 0; r < size; r++ {
		for c := 0; c < size; c++ {
			fmt.Fprintf(&stops, "g%d_%d,Grid %d-%d,%.6f,%.6f\n", r, c, r, c, 50+float64(r)*0.002, 4+float64(c)*0.002)
		}
	}
	routes.WriteString("route_id,route_short_name,route_long_name\n")
	trips.WriteString("route_id,service_id,trip_id,trip_headsign\n")
	stopTimes.WriteString("trip_id,arrival_time,departure_time,stop_id,stop_sequence\n")
	id := 0
	for l := 0; l < 2*lines; l++ {
		idx := (l % lines) * size / lines
		route := fmt.Sprintf("L%d", l)
		fmt.Fprintf(&routes, "%s,%d,Line %d\n", route, l, l)
		seq := make([]string, size)
		for k := 0; k < size; k++ {
			if l < lines {
				seq[k] = fmt.Sprintf("g%d_%d", idx, k)
			} else {
				seq[k] = fmt.Sprintf("g%d_%d", k, idx)
			}
		}
		for dir := 0; dir < 2; dir++ {
			order := seq
			if dir == 1 {
				order = make([]string, size)
				for k := range seq {
					order[k] = seq[size-1-k]
				}
			}
			for start := 5*3600 + 1800; start <= 23*3600+1800; start += 600 {
				tid := fmt.Sprintf("t%d", id)
				id++
				fmt.Fprintf(&trips, "%s,WD,%s,%s\n", route, tid, order[size-1])
				for k, s := range order {
					tm := start + k*90
					fmt.Fprintf(&stopTimes, "%s,%s,%s,%s,%d\n", tid, clockString(tm), clockString(tm), s, k+1)
				}
			}
		}
	}
	files := map[string]string{
		"stops.txt":      stops.String(),
		"routes.txt":     routes.String(),
		"trips.txt":      trips.String(),
		"stop_times.txt": stopTimes.String(),
		"calendar.txt":   "service_id,monday,tuesday,wednesday,thursday,friday,saturday,sunday,start_date,end_date\nWD,1,1,1,1,1,1,1,20261101,20261231\n",
	}
	for name, body := range files {
		if err := os.WriteFile(filepath.Join(dir, name), []byte(body), 0o644); err != nil {
			t.Fatal(err)
		}
	}
}

// TestGridSmoke checks a cross-city journey on a medium grid, which needs
// several transfers, and that every journey it returns is internally consistent.
func TestGridSmoke(t *testing.T) {
	dir := t.TempDir()
	writeGridFeed(t, dir, 20, 8)
	n, rep, err := Load(dir, Options{})
	if err != nil {
		t.Fatal(err)
	}
	if rep.Trips == 0 || rep.Connections == 0 {
		t.Fatalf("empty network: %+v", rep)
	}
	day := mustDay(t, "2026-12-01")
	j, err := n.Plan(Query{From: "g0_0", To: "g19_19", Day: day, Depart: mustClock(t, "08:00"), MinChange: 180})
	if err != nil {
		t.Fatal(err)
	}
	checkJourney(t, j, 180)
	if j.Transfers < 1 {
		t.Fatalf("expected at least one transfer across the grid, got %d", j.Transfers)
	}
	t.Logf("grid journey 08:00 g0_0 -> g19_19: %s", strings.ReplaceAll(j.String(), "\n", " | "))
}

// BenchmarkGridQuery measures Plan on a 60x60-stop city with 60 lines and about
// 13,000 vehicle runs a week (roughly 800k stop times). Load time is logged.
func BenchmarkGridQuery(b *testing.B) {
	dir := b.TempDir()
	writeGridFeed(b, dir, 60, 30)
	n, rep, err := Load(dir, Options{})
	if err != nil {
		b.Fatal(err)
	}
	b.Logf("loaded %d stops, %d runs, %d stop times, %d connections in %s",
		rep.Stops, rep.Trips, rep.StopTimes, rep.Connections, rep.Elapsed.Round(time.Millisecond))

	rng := rand.New(rand.NewSource(7))
	day := mustDay(b, "2026-12-01")
	queries := make([]Query, 512)
	for i := range queries {
		queries[i] = Query{
			From:      fmt.Sprintf("g%d_%d", rng.Intn(60), rng.Intn(60)),
			To:        fmt.Sprintf("g%d_%d", rng.Intn(60), rng.Intn(60)),
			Day:       day,
			Depart:    int32(6*3600 + rng.Intn(14*3600)),
			MinChange: 180,
		}
	}
	b.ResetTimer()
	found := 0
	for i := 0; i < b.N; i++ {
		if j, err := n.Plan(queries[i%len(queries)]); err == nil && j != nil {
			found++
		}
	}
	b.ReportMetric(float64(found)/float64(b.N)*100, "%found")
}
