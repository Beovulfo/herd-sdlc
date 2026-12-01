package busplan

import (
	"bufio"
	"errors"
	"fmt"
	"math/rand"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

// writeSyntheticFeed writes a random but valid city network as GTFS.
// Every route visits stopsPerRoute random stops and runs every headwayMin
// minutes between 05:30 and 23:00, with one trip per run.
func writeSyntheticFeed(tb testing.TB, nStops, nRoutes, stopsPerRoute, headwayMin int, seed int64) string {
	tb.Helper()
	dir := tb.TempDir()
	rng := rand.New(rand.NewSource(seed))

	create := func(name string) (*os.File, *bufio.Writer) {
		f, err := os.Create(filepath.Join(dir, name))
		if err != nil {
			tb.Fatal(err)
		}
		return f, bufio.NewWriterSize(f, 1<<20)
	}
	closeAll := func(f *os.File, w *bufio.Writer) {
		if err := w.Flush(); err != nil {
			tb.Fatal(err)
		}
		if err := f.Close(); err != nil {
			tb.Fatal(err)
		}
	}

	fs, ws := create("stops.txt")
	fmt.Fprintln(ws, "stop_id,stop_name")
	for i := 0; i < nStops; i++ {
		fmt.Fprintf(ws, "S%d,Stop %d\n", i, i)
	}
	closeAll(fs, ws)

	fr, wr := create("routes.txt")
	fmt.Fprintln(wr, "route_id,route_short_name")
	for r := 0; r < nRoutes; r++ {
		fmt.Fprintf(wr, "R%d,%d\n", r, r+1)
	}
	closeAll(fr, wr)

	fc, wc := create("calendar.txt")
	fmt.Fprintln(wc, "service_id,monday,tuesday,wednesday,thursday,friday,saturday,sunday,start_date,end_date")
	fmt.Fprintln(wc, "WK,1,1,1,1,1,1,1,20261101,20261231")
	closeAll(fc, wc)

	ft, wt := create("trips.txt")
	fst, wst := create("stop_times.txt")
	fmt.Fprintln(wt, "route_id,service_id,trip_id")
	fmt.Fprintln(wst, "trip_id,arrival_time,departure_time,stop_id,stop_sequence")
	for r := 0; r < nRoutes; r++ {
		seq := rng.Perm(nStops)[:stopsPerRoute]
		hop := 90 + rng.Intn(60) // seconds between consecutive stops
		for k, start := 0, 5*3600+30*60; start <= 23*3600; k, start = k+1, start+headwayMin*60 {
			trip := fmt.Sprintf("R%d-%d", r, k)
			fmt.Fprintf(wt, "R%d,WK,%s\n", r, trip)
			for p, s := range seq {
				t := start + p*hop
				fmt.Fprintf(wst, "%s,%02d:%02d:%02d,%02d:%02d:%02d,S%d,%d\n", trip,
					t/3600, t/60%60, t%60, t/3600, t/60%60, t%60, s, p+1)
			}
		}
	}
	closeAll(ft, wt)
	closeAll(fst, wst)
	return dir
}

// stopName is the display name the synthetic feed gives stop id "S<n>".
func stopName(id string) string { return "Stop " + id[1:] }

// checkJourney verifies the invariants every returned journey must satisfy.
func checkJourney(t *testing.T, j *Journey, q Query, buf int32) {
	t.Helper()
	if len(j.Legs) == 0 {
		t.Fatalf("journey with no legs for distinct stops %s -> %s", q.From, q.To)
	}
	if j.Legs[0].From != stopName(q.From) {
		t.Fatalf("starts at %q, want %q", j.Legs[0].From, stopName(q.From))
	}
	if last := j.Legs[len(j.Legs)-1]; last.To != stopName(q.To) {
		t.Fatalf("ends at %q, want %q", last.To, stopName(q.To))
	}
	for i, l := range j.Legs {
		if l.depart > l.arrive {
			t.Fatalf("leg %d goes back in time: %+v", i, l)
		}
		if i == 0 {
			continue
		}
		prev := j.Legs[i-1]
		if l.From != prev.To {
			t.Fatalf("leg %d starts at %q but leg %d ended at %q", i, l.From, i-1, prev.To)
		}
		if gap := l.depart - prev.arrive; gap < buf {
			t.Fatalf("leg %d boards %d s after arriving; change time is %d s", i, gap, buf)
		}
	}
	if j.depart > j.arrive {
		t.Fatalf("journey arrives before it leaves")
	}
}

// reachableIgnoringTime is an independent check: a breadth-first search over
// the day's connections, ignoring times. If it finds a path, the planner
// must not claim the stops are unlinked.
func reachableIgnoringTime(n *Network, from, to string) bool {
	day := n.dayFor(20261201)
	adj := map[int32][]int32{}
	for _, c := range day.conns {
		adj[c.from] = append(adj[c.from], c.to)
	}
	src := n.f.stopIndex[from]
	dst := n.f.stopIndex[to]
	seen := map[int32]bool{src: true}
	queue := []int32{src}
	for len(queue) > 0 {
		cur := queue[0]
		queue = queue[1:]
		if cur == dst {
			return true
		}
		for _, nx := range adj[cur] {
			if !seen[nx] {
				seen[nx] = true
				queue = append(queue, nx)
			}
		}
	}
	return false
}

func TestSyntheticNetworkInvariants(t *testing.T) {
	if testing.Short() {
		t.Skip("skipping synthetic network test in -short mode")
	}
	dir := writeSyntheticFeed(t, 400, 60, 12, 15, 1)
	n, err := Load(dir)
	if err != nil {
		t.Fatal(err)
	}
	rng := rand.New(rand.NewSource(7))
	found, none := 0, 0
	for i := 0; i < 300; i++ {
		from := fmt.Sprintf("S%d", rng.Intn(400))
		to := fmt.Sprintf("S%d", rng.Intn(400))
		if from == to {
			continue
		}
		dep := fmt.Sprintf("%02d:%02d", 5+rng.Intn(16), rng.Intn(60))
		q := Query{From: from, To: to, Date: "2026-12-01", Depart: dep}
		j, err := n.Plan(q)
		var nj *NoJourneyError
		switch {
		case errors.As(err, &nj):
			none++
			if strings.Contains(nj.Message, "no bus services link") && reachableIgnoringTime(n, from, to) {
				t.Fatalf("planner says %s and %s are not linked, but a path exists", from, to)
			}
			continue
		case err != nil:
			t.Fatalf("query %+v: %v", q, err)
		}
		found++
		checkJourney(t, j, q, defaultTransferSeconds)

		// A later departure can never arrive earlier.
		later := q
		later.Depart = fmt.Sprintf("%02d:%02d", (j.depart+1800)/3600, (j.depart+1800)/60%60)
		if j2, err := n.Plan(later); err == nil && j2.arrive < j.arrive {
			t.Fatalf("leaving later (%s) arrives earlier (%s) than leaving %s (%s)",
				later.Depart, j2.ArriveTime, dep, j.ArriveTime)
		}
	}
	if found == 0 {
		t.Fatal("no journeys found at all on the synthetic network")
	}
	t.Logf("synthetic network: %d stops, %d trips; %d journeys found, %d not possible",
		n.NumStops(), n.NumTrips(), found, none)
}

func BenchmarkPlanLarge(b *testing.B) {
	// About 3000 stops, 400 routes and 500k connections per day.
	dir := writeSyntheticFeed(b, 3000, 400, 20, 15, 42)
	n, err := Load(dir)
	if err != nil {
		b.Fatal(err)
	}
	n.dayFor(20261201) // build the day's connections outside the timed loop
	rng := rand.New(rand.NewSource(3))
	queries := make([]Query, 256)
	for i := range queries {
		queries[i] = Query{
			From:   fmt.Sprintf("S%d", rng.Intn(3000)),
			To:     fmt.Sprintf("S%d", rng.Intn(3000)),
			Date:   "2026-12-01",
			Depart: fmt.Sprintf("%02d:%02d", 6+rng.Intn(14), rng.Intn(60)),
		}
	}
	b.ResetTimer()
	for i := 0; i < b.N; i++ {
		_, _ = n.Plan(queries[i%len(queries)])
	}
}

func TestFormatClock(t *testing.T) {
	cases := map[int32]string{
		0:     "00:00",
		30600: "08:30",
		91800: "01:30 (+1d)",
	}
	for sec, want := range cases {
		if got := formatClock(sec); got != want {
			t.Errorf("formatClock(%d) = %q, want %q", sec, got, want)
		}
	}
}
