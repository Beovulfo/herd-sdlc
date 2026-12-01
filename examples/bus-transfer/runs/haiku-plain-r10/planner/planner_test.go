package planner

import (
	"fmt"
	"math/rand"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

const calendarAll = "service_id,monday,tuesday,wednesday,thursday,friday,saturday,sunday,start_date,end_date\n" +
	"ALL,1,1,1,1,1,1,1,20260101,20271231\n"

const routesHeader = "route_id,route_short_name,route_long_name\n"
const tripsHeader = "route_id,service_id,trip_id,trip_headsign\n"
const stopTimesHeader = "trip_id,arrival_time,departure_time,stop_id,stop_sequence\n"

// Stops A..D lie roughly 7 km apart, so no walking links form in these tests.
const stopsFar = "stop_id,stop_name,stop_lat,stop_lon\n" +
	"A,Alpha,50.000,4.000\n" +
	"B,Bravo,50.050,4.050\n" +
	"C,Charlie,50.100,4.100\n" +
	"D,Delta,50.150,4.150\n"

func writeFeed(tb testing.TB, files map[string]string) string {
	tb.Helper()
	dir := tb.TempDir()
	for name, content := range files {
		if err := os.WriteFile(filepath.Join(dir, name), []byte(content), 0o644); err != nil {
			tb.Fatal(err)
		}
	}
	return dir
}

func load(tb testing.TB, files map[string]string, opt BuildOptions) *Network {
	tb.Helper()
	net, rep, err := LoadGTFS(writeFeed(tb, files), opt)
	if err != nil {
		tb.Fatal(err)
	}
	if rep.SkippedTrips != 0 {
		tb.Fatalf("unexpected skipped trips: %v", rep.Warnings)
	}
	return net
}

func query(tb testing.TB, net *Network, from, to, depart string, mc int32, days int, date string) Result {
	tb.Helper()
	f, err := net.ResolveStop(from)
	if err != nil {
		tb.Fatal(err)
	}
	t, err := net.ResolveStop(to)
	if err != nil {
		tb.Fatal(err)
	}
	dep, err := ParseClock(depart)
	if err != nil {
		tb.Fatal(err)
	}
	d, err := ParseDate(date)
	if err != nil {
		tb.Fatal(err)
	}
	res, err := NewSearcher(net).Earliest(Query{From: f, To: t, Date: d, Depart: dep, MinChange: mc, DaysAhead: days})
	if err != nil {
		tb.Fatal(err)
	}
	return res
}

func wantArrival(t *testing.T, res Result, arrive string) {
	t.Helper()
	want, err := ParseClock(arrive)
	if err != nil {
		t.Fatal(err)
	}
	if !res.Found {
		t.Fatalf("expected a journey arriving %s, got: %s", arrive, res.Reason)
	}
	if res.Arrive != want {
		t.Fatalf("arrival %s, want %s\n%s", Clock(res.Arrive), arrive, res.Format())
	}
}

func busIDs(res Result) []string {
	var ids []string
	for _, l := range res.Legs {
		if l.Mode == "bus" {
			ids = append(ids, l.Trip)
		}
	}
	return ids
}

func TestDirectRide(t *testing.T) {
	net := load(t, map[string]string{
		"stops.txt":      stopsFar,
		"routes.txt":     routesHeader + "R1,1,Line 1\n",
		"trips.txt":      tripsHeader + "R1,ALL,T1,Bravo\nR1,ALL,T2,Charlie\n",
		"stop_times.txt": stopTimesHeader + "T1,08:00:00,08:00:00,A,1\nT1,08:20:00,08:20:00,B,2\nT1,08:40:00,08:40:00,C,3\n" + "T2,09:00:00,09:00:00,A,1\nT2,09:30:00,09:30:00,B,2\n",
		"calendar.txt":   calendarAll,
	}, BuildOptions{})

	res := query(t, net, "A", "B", "07:50:00", 180, 0, "2026-12-01")
	wantArrival(t, res, "08:20:00")
	if len(res.Legs) != 1 || res.Changes != 0 || busIDs(res)[0] != "T1" {
		t.Fatalf("expected one ride on T1, got %+v", res.Legs)
	}

	res = query(t, net, "A", "C", "07:50:00", 180, 0, "2026-12-01")
	wantArrival(t, res, "08:40:00")

	// Leaving at 08:01 misses T1, and T2 does not serve C.
	res = query(t, net, "A", "C", "08:01:00", 180, 0, "2026-12-01")
	if res.Found {
		t.Fatalf("expected no journey, got %s", res.Format())
	}
	if !strings.Contains(res.Reason, "no sequence of buses") {
		t.Fatalf("unexpected reason: %s", res.Reason)
	}
}

func TestChangeTimeIsRespected(t *testing.T) {
	// Alight at C at 08:10. The connecting bus leaves C at 08:12 or 08:15.
	files := map[string]string{
		"stops.txt":  stopsFar,
		"routes.txt": routesHeader + "R1,1,Line 1\nR2,2,Line 2\n",
		"trips.txt":  tripsHeader + "R1,ALL,T1,Charlie\nR2,ALL,T2,Bravo\nR2,ALL,T3,Bravo\n",
		"stop_times.txt": stopTimesHeader +
			"T1,08:00:00,08:00:00,A,1\nT1,08:10:00,08:10:00,C,2\n" +
			"T2,08:12:00,08:12:00,C,1\nT2,08:30:00,08:30:00,B,2\n" +
			"T3,08:15:00,08:15:00,C,1\nT3,08:33:00,08:33:00,B,2\n",
		"calendar.txt": calendarAll,
	}
	net := load(t, files, BuildOptions{})

	// 3 minutes needed: ready at 08:13, so the 08:12 bus is missed.
	res := query(t, net, "A", "B", "07:55:00", 180, 0, "2026-12-01")
	wantArrival(t, res, "08:33:00")
	if res.Changes != 1 || busIDs(res)[1] != "T3" {
		t.Fatalf("expected change onto T3, got %v", busIDs(res))
	}

	// 2 minutes needed: the 08:12 bus is just catchable.
	res = query(t, net, "A", "B", "07:55:00", 120, 0, "2026-12-01")
	wantArrival(t, res, "08:30:00")
	if busIDs(res)[1] != "T2" {
		t.Fatalf("expected change onto T2, got %v", busIDs(res))
	}

	// 6 minutes needed: ready at 08:16, after the last connecting bus at 08:15.
	res = query(t, net, "A", "B", "07:55:00", 360, 0, "2026-12-01")
	if res.Found {
		t.Fatalf("expected no journey with a 6 minute change, got %s", res.Format())
	}
	if !strings.Contains(res.Reason, "6 min") {
		t.Fatalf("reason should mention the change time: %s", res.Reason)
	}
}

func TestOvernightTrip(t *testing.T) {
	net := load(t, map[string]string{
		"stops.txt":      stopsFar,
		"routes.txt":     routesHeader + "R3,3,Night\n",
		"trips.txt":      tripsHeader + "R3,ALL,N1,Bravo\n",
		"stop_times.txt": stopTimesHeader + "N1,25:10:00,25:10:00,A,1\nN1,25:40:00,25:40:00,B,2\n",
		"calendar.txt":   calendarAll,
	}, BuildOptions{})
	res := query(t, net, "A", "B", "23:50:00", 180, 0, "2026-12-01")
	wantArrival(t, res, "25:40:00")
	if got := Clock(res.Arrive); got != "01:40 (+1 day)" {
		t.Fatalf("clock %q", got)
	}
}

func TestCalendarAndExceptions(t *testing.T) {
	net := load(t, map[string]string{
		"stops.txt":  stopsFar,
		"routes.txt": routesHeader + "R1,1,Line 1\n",
		"trips.txt":  tripsHeader + "R1,WEEKDAY,W1,Bravo\n",
		"stop_times.txt": stopTimesHeader +
			"W1,09:00:00,09:00:00,A,1\nW1,09:30:00,09:30:00,B,2\n",
		"calendar.txt": "service_id,monday,tuesday,wednesday,thursday,friday,saturday,sunday,start_date,end_date\n" +
			"WEEKDAY,1,1,1,1,1,0,0,20260101,20271231\n",
		"calendar_dates.txt": "service_id,date,exception_type\nWEEKDAY,20261207,2\n",
	}, BuildOptions{})

	// 2026-12-05 is a Saturday: no service that day.
	res := query(t, net, "A", "B", "08:00:00", 180, 0, "2026-12-05")
	if res.Found {
		t.Fatalf("expected no Saturday service")
	}
	if !strings.Contains(res.Reason, "no bus can be caught") {
		t.Fatalf("unexpected reason: %s", res.Reason)
	}
	// The next weekday is Monday 2026-12-07, but that is removed by calendar_dates.
	res = query(t, net, "A", "B", "08:00:00", 180, 1, "2026-12-05")
	if res.Found {
		t.Fatalf("Monday 2026-12-07 should be cancelled")
	}
	// Tuesday 2026-12-08 is the first running day.
	res = query(t, net, "A", "B", "08:00:00", 180, 3, "2026-12-05")
	if !res.Found {
		t.Fatalf("expected a journey on Tuesday: %s", res.Reason)
	}
	// Three days after Saturday 2026-12-05 is Tuesday 2026-12-08, arriving 09:30 on that day.
	if want := int32(3*secondsPerDay + 9*3600 + 30*60); res.Arrive != want {
		t.Fatalf("arrival %s, want 09:30 on Tuesday\n%s", Clock(res.Arrive), res.Format())
	}
	if res.Legs[0].ServiceDate != mustDate(t, "2026-12-08") {
		t.Fatalf("service date %v", res.Legs[0].ServiceDate)
	}
}

func mustDate(t testing.TB, s string) Day {
	t.Helper()
	d, err := ParseDate(s)
	if err != nil {
		t.Fatal(err)
	}
	return d
}

func TestNotConnectedIsReportedAsSuch(t *testing.T) {
	net := load(t, map[string]string{
		"stops.txt":  stopsFar + "E,Echo,51.000,5.000\nF,Foxtrot,51.010,5.010\n",
		"routes.txt": routesHeader + "R1,1,Line 1\nR9,9,Island\n",
		"trips.txt":  tripsHeader + "R1,ALL,T1,Bravo\nR9,ALL,I1,Foxtrot\n",
		"stop_times.txt": stopTimesHeader +
			"T1,08:00:00,08:00:00,A,1\nT1,08:30:00,08:30:00,B,2\n" +
			"I1,08:00:00,08:00:00,E,1\nI1,08:10:00,08:10:00,F,2\n",
		"calendar.txt": calendarAll,
	}, BuildOptions{})
	res := query(t, net, "A", "E", "07:00:00", 180, 2, "2026-12-01")
	if res.Found {
		t.Fatal("A and E are not connected")
	}
	if !strings.Contains(res.Reason, "cannot be reached") {
		t.Fatalf("reason should say the stops are not connected: %s", res.Reason)
	}
}

func TestWalkingLinksNearbyStops(t *testing.T) {
	// Z is about 100 m north of A. The bus leaves Z at 08:05.
	files := map[string]string{
		"stops.txt": "stop_id,stop_name,stop_lat,stop_lon\n" +
			"A,Alpha,50.000,4.000\nZ,Zeta,50.0009,4.000\nB,Bravo,50.050,4.050\n",
		"routes.txt": routesHeader + "R1,1,Line 1\nR0,0,Odd\n",
		"trips.txt":  tripsHeader + "R1,ALL,T9,Bravo\nR0,ALL,T0,Bravo\n",
		"stop_times.txt": stopTimesHeader +
			"T9,08:05:00,08:05:00,Z,1\nT9,08:25:00,08:25:00,B,2\n" +
			"T0,23:00:00,23:00:00,A,1\nT0,23:30:00,23:30:00,B,2\n",
		"calendar.txt": calendarAll,
	}
	net := load(t, files, BuildOptions{MaxWalkMeters: 400, WalkSpeed: 1})

	// Walking takes about 100 s, so leaving at 08:00 gets to Z at 08:01:40 and the 08:05 bus is caught.
	res := query(t, net, "A", "B", "08:00:00", 180, 0, "2026-12-01")
	wantArrival(t, res, "08:25:00")
	if len(res.Legs) != 2 || res.Legs[0].Mode != "walk" || res.Legs[1].Mode != "bus" {
		t.Fatalf("expected walk then bus, got %+v", res.Legs)
	}

	// Leaving at 08:04:30 gets to Z at 08:06:10, which is too late for the 08:05 bus,
	// so the only option left that day is the 23:00 bus from A.
	res = query(t, net, "A", "B", "08:04:30", 180, 0, "2026-12-01")
	wantArrival(t, res, "23:30:00")
	if ids := busIDs(res); len(ids) != 1 || ids[0] != "T0" {
		t.Fatalf("expected only T0, got %v", ids)
	}
}

// bruteEarliest checks every boarding and alighting explicitly, with no clever
// pruning. It is used as the reference for the search on a single service day.
func bruteEarliest(n *Network, from, to, depart, mc int32) (int32, bool) {
	seqs := make([][]Conn, len(n.trips))
	for _, c := range n.conns {
		seqs[c.Trip] = append(seqs[c.Trip], c)
	}
	ready := make([]int32, len(n.Stops))
	for i := range ready {
		ready[i] = inf
	}
	ready[from] = depart
	best := inf
	for changed := true; changed; {
		changed = false
		for _, seq := range seqs {
			for j := range seq {
				if ready[seq[j].From] > seq[j].Dep {
					continue
				}
				for i := j; i < len(seq); i++ {
					if seq[i].To == to && seq[i].Arr < best {
						best = seq[i].Arr
					}
					if cand := seq[i].Arr + mc; cand < ready[seq[i].To] {
						ready[seq[i].To] = cand
						changed = true
					}
				}
			}
		}
	}
	return best, best != inf
}

func fmtClock(sec int) string {
	return fmt.Sprintf("%02d:%02d:%02d", sec/3600, sec/60%60, sec%60)
}

func TestMatchesBruteForceOnRandomNetworks(t *testing.T) {
	rng := rand.New(rand.NewSource(7))
	const day = "2026-12-01"
	for iter := 0; iter < 300; iter++ {
		nStops := 3 + rng.Intn(7)
		nTrips := 2 + rng.Intn(14)

		var stops, trips, stopTimes strings.Builder
		stops.WriteString("stop_id,stop_name,stop_lat,stop_lon\n")
		for s := 0; s < nStops; s++ {
			fmt.Fprintf(&stops, "S%d,Stop %d,50.0,4.0\n", s, s)
		}
		trips.WriteString(tripsHeader)
		stopTimes.WriteString(stopTimesHeader)
		for tr := 0; tr < nTrips; tr++ {
			k := 2 + rng.Intn(4)
			if k > nStops {
				k = nStops
			}
			order := rng.Perm(nStops)[:k]
			cur := 6*3600 + rng.Intn(600)*60
			fmt.Fprintf(&trips, "R1,ALL,T%d,x\n", tr)
			for j, s := range order {
				if j > 0 {
					cur += (1 + rng.Intn(10)) * 60
				}
				dep := cur
				if j < k-1 {
					dep += rng.Intn(2) * 60
				}
				fmt.Fprintf(&stopTimes, "T%d,%s,%s,S%d,%d\n", tr, fmtClock(cur), fmtClock(dep), s, j+1)
				cur = dep
			}
		}
		net := load(t, map[string]string{
			"stops.txt":      stops.String(),
			"routes.txt":     routesHeader + "R1,1,Line 1\n",
			"trips.txt":      trips.String(),
			"stop_times.txt": stopTimes.String(),
			"calendar.txt":   calendarAll,
		}, BuildOptions{})

		for q := 0; q < 20; q++ {
			from := int32(rng.Intn(nStops))
			to := int32(rng.Intn(nStops))
			if from == to || len(net.FindStops(fmt.Sprintf("S%d", from))) == 0 {
				continue
			}
			depart := int32(6*3600 + rng.Intn(600)*60)
			mc := int32([]int{60, 120, 180, 300}[rng.Intn(4)])
			want, ok := bruteEarliest(net, net.stopIdx[fmt.Sprintf("S%d", from)], net.stopIdx[fmt.Sprintf("S%d", to)], depart, mc)

			res, err := NewSearcher(net).Earliest(Query{
				From: net.stopIdx[fmt.Sprintf("S%d", from)], To: net.stopIdx[fmt.Sprintf("S%d", to)],
				Date: mustDate(t, day), Depart: depart, MinChange: mc, DaysAhead: 0,
			})
			if err != nil {
				t.Fatal(err)
			}
			if res.Found != ok || (ok && res.Arrive != want) {
				t.Fatalf("iter %d: search found=%v arrive=%d, brute found=%v arrive=%d (from S%d to S%d at %d, mc %d)",
					iter, res.Found, res.Arrive, ok, want, from, to, depart, mc)
			}
			if !ok {
				continue
			}
			// Check the journey itself: legs are consecutive, and every change respects MinChange.
			at := depart
			for i, l := range res.Legs {
				if l.Depart < at {
					t.Fatalf("iter %d: leg %d departs before the traveller is there", iter, i)
				}
				if i > 0 && l.Mode == "bus" && res.Legs[i-1].Mode == "bus" {
					if res.Legs[i-1].To != l.From {
						t.Fatalf("iter %d: buses do not meet", iter)
					}
					if l.Depart-res.Legs[i-1].Arrive < mc {
						t.Fatalf("iter %d: change of %ds, need %ds", iter, l.Depart-res.Legs[i-1].Arrive, mc)
					}
				}
				at = l.Arrive
			}
			if at != res.Arrive {
				t.Fatalf("iter %d: journey ends at %d, result says %d", iter, at, res.Arrive)
			}
		}
	}
}

// gridFeed builds a size x size grid of stops served by one bus line per row
// and per column, running every `every` minutes from 06:00 to 22:00.
func gridFeed(size, every int) map[string]string {
	var stops, routes, trips, stopTimes strings.Builder
	stops.WriteString("stop_id,stop_name,stop_lat,stop_lon\n")
	for r := 0; r < size; r++ {
		for c := 0; c < size; c++ {
			fmt.Fprintf(&stops, "S%d_%d,Stop %d/%d,%.5f,%.5f\n", r, c, r, c, 50+0.001*float64(r), 4+0.001*float64(c))
		}
	}
	routes.WriteString(routesHeader)
	trips.WriteString(tripsHeader)
	stopTimes.WriteString(stopTimesHeader)
	for line := 0; line < 2*size; line++ {
		rid := fmt.Sprintf("L%d", line)
		fmt.Fprintf(&routes, "%s,%d,Line %d\n", rid, line, line)
		for start := 6 * 3600; start < 22*3600; start += every * 60 {
			tid := fmt.Sprintf("%s_%d", rid, start)
			fmt.Fprintf(&trips, "%s,ALL,%s,end\n", rid, tid)
			for j := 0; j < size; j++ {
				var stop string
				if line < size {
					stop = fmt.Sprintf("S%d_%d", line, j)
				} else {
					stop = fmt.Sprintf("S%d_%d", j, line-size)
				}
				tm := start + j*60
				fmt.Fprintf(&stopTimes, "%s,%s,%s,%s,%d\n", tid, fmtClock(tm), fmtClock(tm), stop, j+1)
			}
		}
	}
	return map[string]string{
		"stops.txt":      stops.String(),
		"routes.txt":     routes.String(),
		"trips.txt":      trips.String(),
		"stop_times.txt": stopTimes.String(),
		"calendar.txt":   calendarAll,
	}
}

func TestLargeGridNetwork(t *testing.T) {
	net := load(t, gridFeed(40, 10), DefaultBuildOptions())
	res := query(t, net, "S0_0", "S39_39", "06:30:00", 180, 0, "2026-12-01")
	if !res.Found {
		t.Fatalf("corner-to-corner journey not found: %s", res.Reason)
	}
	if res.Changes < 1 {
		t.Fatalf("expected at least one change, got %d", res.Changes)
	}
	if res.Arrive > 9*3600 {
		t.Fatalf("journey implausibly late: %s", Clock(res.Arrive))
	}
}

func BenchmarkLargeGridQuery(b *testing.B) {
	net := load(b, gridFeed(100, 5), DefaultBuildOptions())
	b.Logf("%d trips, %d connections", net.NumTrips(), net.NumConnections())
	s := NewSearcher(net)
	from, _ := net.ResolveStop("S0_0")
	to, _ := net.ResolveStop("S99_99")
	dep, _ := ParseClock("07:00:00")
	q := Query{From: from, To: to, Date: mustDate(b, "2026-12-01"), Depart: dep, MinChange: 180, DaysAhead: 1}
	b.ResetTimer()
	for i := 0; i < b.N; i++ {
		if _, err := s.Earliest(q); err != nil {
			b.Fatal(err)
		}
	}
}

func TestClockAndDates(t *testing.T) {
	if v, err := ParseClock("25:10"); err != nil || v != 25*3600+600 {
		t.Fatalf("ParseClock(25:10) = %d, %v", v, err)
	}
	if _, err := ParseClock("8am"); err == nil {
		t.Fatal("expected an error for 8am")
	}
	if d := mustDate(t, "2026-12-01"); Weekday(d) != 2 { // Tuesday
		t.Fatalf("2026-12-01 weekday %d", Weekday(d))
	}
}
