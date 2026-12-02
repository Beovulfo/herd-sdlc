package busplanner

import (
	"errors"
	"fmt"
	"math"
	"math/rand"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"
)

// writeFeed writes GTFS text files into dir. Keys are file names.
func writeFeed(t *testing.T, dir string, files map[string]string) {
	t.Helper()
	for name, content := range files {
		if err := os.WriteFile(filepath.Join(dir, name), []byte(content), 0o644); err != nil {
			t.Fatal(err)
		}
	}
}

func hms(s int64) string {
	return fmt.Sprintf("%02d:%02d:%02d", s/3600, s/60%60, s%60)
}

// randomFeed writes a small random GTFS feed with several services, calendar
// exceptions, overnight trips, repeated stops and empty intermediate times.
func randomFeed(rng *rand.Rand, nStops, nTrips int) map[string]string {
	var stops, trips, times, cal, calDates strings.Builder
	stops.WriteString("stop_id,stop_name,stop_lat,stop_lon\n")
	for i := 0; i < nStops; i++ {
		fmt.Fprintf(&stops, "S%d,Stop %d,0,0\n", i, i)
	}
	trips.WriteString("route_id,service_id,trip_id\n")
	times.WriteString("trip_id,arrival_time,departure_time,stop_id,stop_sequence\n")
	cal.WriteString("service_id,monday,tuesday,wednesday,thursday,friday,saturday,sunday,start_date,end_date\n")
	for s := 0; s < 3; s++ {
		var flags [7]string
		for d := range flags {
			flags[d] = "0"
			if rng.Intn(3) > 0 {
				flags[d] = "1"
			}
		}
		fmt.Fprintf(&cal, "SV%d,%s,20261129,20261204\n", s, strings.Join(flags[:], ","))
	}
	calDates.WriteString("service_id,date,exception_type\n")
	for s := 0; s < 3; s++ {
		for d := 0; d < 6; d++ {
			switch rng.Intn(6) {
			case 0:
				fmt.Fprintf(&calDates, "SV%d,202612%02d,2\n", s, 1+d)
			case 1:
				fmt.Fprintf(&calDates, "SV%d,202612%02d,1\n", s, 1+d)
			}
		}
	}
	for i := 0; i < nTrips; i++ {
		fmt.Fprintf(&trips, "R%d,SV%d,T%d\n", i%3, rng.Intn(3), i)
		n := 2 + rng.Intn(5)
		t := int64(rng.Intn(2*86400 + 6*3600))
		for k := 0; k < n; k++ {
			arr := t
			dep := arr + int64(rng.Intn(120))
			arrS, depS := hms(arr), hms(dep)
			if rng.Intn(5) == 0 {
				arrS = ""
			}
			stop := rng.Intn(nStops)
			fmt.Fprintf(&times, "T%d,%s,%s,S%d,%d\n", i, arrS, depS, stop, k+1)
			t = dep + int64(60+rng.Intn(900))
		}
	}
	return map[string]string{
		"stops.txt":          stops.String(),
		"trips.txt":          trips.String(),
		"stop_times.txt":     times.String(),
		"calendar.txt":       cal.String(),
		"calendar_dates.txt": calDates.String(),
	}
}

// referenceEarliest is a slow, independent implementation: it repeatedly
// relaxes every bus run until nothing changes. It is used only in tests.
func referenceEarliest(tt *Timetable, src, dst int32, depart, minChange, maxSpan int64) (int64, bool) {
	const inf = math.MaxInt64
	deadline := depart + maxSpan
	arr := make([]int64, len(tt.Stops))
	board := make([]int64, len(tt.Stops))
	for i := range arr {
		arr[i], board[i] = inf, inf
	}
	arr[src], board[src] = depart, depart
	first := floorDiv(depart, daySeconds) - 1
	last := floorDiv(deadline, daySeconds)
	for changed := true; changed; {
		changed = false
		for ti := range tt.Trips {
			tr := &tt.Trips[ti]
			for day := first; day <= last; day++ {
				if !tt.runsOn(int32(ti), day) {
					continue
				}
				boarded := false
				for i, s := range tr.Stops {
					if boarded {
						a := day*daySeconds + int64(tr.Arr[i])
						if a <= deadline && a < arr[s] {
							arr[s] = a
							changed = true
						}
						if a+minChange < board[s] {
							board[s] = a + minChange
							changed = true
						}
					}
					dep := day*daySeconds + int64(tr.Dep[i])
					if !boarded && i+1 < len(tr.Stops) && board[s] <= dep && dep >= depart && dep <= deadline {
						boarded = true
					}
				}
			}
		}
	}
	return arr[dst], arr[dst] != inf
}

func checkJourney(t *testing.T, j *Journey, src, dst int32, depart, minChange int64) {
	t.Helper()
	if len(j.Rides) == 0 {
		t.Fatalf("journey has no rides")
	}
	if j.Rides[0].Visits[0].Stop != src && !containsStop(j, src) {
		t.Fatalf("journey does not start at the source")
	}
	if j.Depart < depart {
		t.Fatalf("journey departs %d before requested %d", j.Depart, depart)
	}
	if last := j.Rides[len(j.Rides)-1].Visits; last[len(last)-1].Stop != dst {
		t.Fatalf("journey does not end at the destination")
	}
	if len(j.Changes) != len(j.Rides)-1 {
		t.Fatalf("got %d changes for %d rides", len(j.Changes), len(j.Rides))
	}
	for k, r := range j.Rides {
		for v := 1; v < len(r.Visits); v++ {
			if r.Visits[v].Arr < r.Visits[v-1].Dep {
				t.Fatalf("ride %d goes backwards in time", k)
			}
		}
		if k > 0 {
			prev := j.Rides[k-1].Visits
			gap := r.Visits[0].Dep - prev[len(prev)-1].Arr
			if gap < minChange {
				t.Fatalf("change %d has %d s, need %d", k, gap, minChange)
			}
			if r.Visits[0].Stop != prev[len(prev)-1].Stop {
				t.Fatalf("ride %d does not start where the previous one ended", k)
			}
		}
	}
}

func containsStop(j *Journey, s int32) bool {
	for _, r := range j.Rides {
		for _, v := range r.Visits {
			if v.Stop == s {
				return true
			}
		}
	}
	return false
}

func TestPlannerMatchesReference(t *testing.T) {
	rng := rand.New(rand.NewSource(1))
	base := dayNumber(time.Date(2026, 11, 30, 0, 0, 0, 0, time.UTC)) * daySeconds
	checked, found := 0, 0
	for iter := 0; iter < 400; iter++ {
		dir := t.TempDir()
		writeFeed(t, dir, randomFeed(rng, 3+rng.Intn(6), 3+rng.Intn(12)))
		tt, err := Load(dir)
		if err != nil {
			t.Fatalf("load: %v", err)
		}
		mc := []int64{0, 60, 180, 600}[rng.Intn(4)]
		const span = 36 * 3600
		p := NewPlanner(tt, time.Duration(mc)*time.Second, span*time.Second)
		for q := 0; q < 25; q++ {
			src := int32(rng.Intn(len(tt.Stops)))
			dst := int32(rng.Intn(len(tt.Stops)))
			if src == dst {
				continue
			}
			depart := base + rng.Int63n(3*daySeconds)
			want, ok := referenceEarliest(tt, src, dst, depart, mc, span)
			j, err := p.Plan([]int32{src}, []int32{dst}, depart)
			checked++
			if !ok {
				if err == nil {
					t.Fatalf("iter %d: planner found a journey arriving %s, reference found none", iter, FormatTime(j.Arrive))
				}
				var nj *NoJourneyError
				if !errors.As(err, &nj) {
					t.Fatalf("iter %d: unexpected error %v", iter, err)
				}
				continue
			}
			if err != nil {
				t.Fatalf("iter %d: planner found no journey, reference arrives %s: %v", iter, FormatTime(want), err)
			}
			found++
			if j.Arrive != want {
				t.Fatalf("iter %d: planner arrives %s, reference %s", iter, FormatTime(j.Arrive), FormatTime(want))
			}
			checkJourney(t, j, src, dst, depart, mc)
		}
	}
	if found < 100 {
		t.Fatalf("only %d of %d queries had journeys; the test is not exercising much", found, checked)
	}
}

// smallFeed: A -> B by bus X (08:00 to 08:10); then B -> C by bus Y leaving B at
// the given time; plus an isolated stop D.
func smallFeed(t *testing.T, yDepB string) *Timetable {
	t.Helper()
	dir := t.TempDir()
	writeFeed(t, dir, map[string]string{
		"stops.txt":      "stop_id,stop_name\nA,Alpha\nB,Bravo\nC,Charlie\nD,Delta\n",
		"routes.txt":     "route_id,route_short_name\nr1,1\nr2,2\n",
		"trips.txt":      "route_id,service_id,trip_id\nr1,WK,X\nr2,WK,Y\n",
		"calendar.txt":   "service_id,monday,tuesday,wednesday,thursday,friday,saturday,sunday,start_date,end_date\nWK,1,1,1,1,1,1,1,20261201,20261231\n",
		"stop_times.txt": "trip_id,arrival_time,departure_time,stop_id,stop_sequence\nX,08:00:00,08:00:00,A,1\nX,08:10:00,08:10:00,B,2\nY," + yDepB + "," + yDepB + ",B,1\nY,08:25:00,08:25:00,C,2\n",
	})
	tt, err := Load(dir)
	if err != nil {
		t.Fatal(err)
	}
	return tt
}

func stopID(t *testing.T, tt *Timetable, id string) int32 {
	t.Helper()
	i, ok := tt.stopIdx[id]
	if !ok {
		t.Fatalf("no stop %s", id)
	}
	return i
}

func TestMinimumChangeTime(t *testing.T) {
	depart := dayNumber(time.Date(2026, 12, 1, 0, 0, 0, 0, time.UTC))*daySeconds + 7*3600

	// Bus Y leaves B 2 minutes after X arrives: too tight for the 3-minute default.
	tt := smallFeed(t, "08:12:00")
	src, dst := []int32{stopID(t, tt, "A")}, []int32{stopID(t, tt, "C")}
	if _, err := NewPlanner(tt, DefaultMinChange, DefaultMaxJourney).Plan(src, dst, depart); err == nil {
		t.Fatal("expected no journey with a 2-minute change and a 3-minute minimum")
	}
	// The same timetable works once the minimum change is 2 minutes.
	j, err := NewPlanner(tt, 2*time.Minute, DefaultMaxJourney).Plan(src, dst, depart)
	if err != nil {
		t.Fatalf("with 2-minute minimum: %v", err)
	}
	if len(j.Rides) != 2 || FormatClock(j.Arrive) != "08:25" {
		t.Fatalf("want 2 rides arriving 08:25, got %d rides arriving %s", len(j.Rides), FormatTime(j.Arrive))
	}

	// With a 3-minute change and bus Y at 08:13 the change is fine.
	tt = smallFeed(t, "08:13:00")
	j, err = NewPlanner(tt, DefaultMinChange, DefaultMaxJourney).Plan(
		[]int32{stopID(t, tt, "A")}, []int32{stopID(t, tt, "C")}, depart)
	if err != nil {
		t.Fatalf("08:13 connection: %v", err)
	}
	if len(j.Changes) != 1 || FormatClock(j.Arrive) != "08:25" {
		t.Fatalf("want one change and arrival 08:25, got %d changes, arrival %s", len(j.Changes), FormatTime(j.Arrive))
	}
}

func TestNoJourneyReasons(t *testing.T) {
	depart := dayNumber(time.Date(2026, 12, 1, 0, 0, 0, 0, time.UTC))*daySeconds + 7*3600
	tt := smallFeed(t, "08:13:00")
	p := NewPlanner(tt, DefaultMinChange, DefaultMaxJourney)
	short := NewPlanner(tt, DefaultMinChange, time.Hour)

	cases := []struct {
		name     string
		planner  *Planner
		from, to string
		depart   int64
		want     string
	}{
		{"unconnected stop", p, "A", "D", depart, "separate parts of the network"},
		{"no departures from the end of the line", p, "C", "A", depart, "no bus leaves"},
		{"journey longer than the search window", short, "A", "C", depart + 90*60, "no sequence of buses"},
	}
	for _, c := range cases {
		_, err := c.planner.Plan([]int32{stopID(t, tt, c.from)}, []int32{stopID(t, tt, c.to)}, c.depart)
		var nj *NoJourneyError
		if !errors.As(err, &nj) {
			t.Fatalf("%s: want NoJourneyError, got %v", c.name, err)
		}
		if !strings.Contains(nj.Reason, c.want) {
			t.Fatalf("%s: reason %q does not contain %q", c.name, nj.Reason, c.want)
		}
	}
}

func TestSameStopAndFindStops(t *testing.T) {
	tt := smallFeed(t, "08:13:00")
	if _, err := NewPlanner(tt, 0, DefaultMaxJourney).Plan([]int32{0}, []int32{0}, 0); err == nil {
		t.Fatal("same start and destination should be an error")
	}
	if _, err := tt.FindStops("nowhere"); err == nil {
		t.Fatal("unknown stop should be an error")
	}
	got, err := tt.FindStops("bravo")
	if err != nil || len(got) != 1 || tt.Stops[got[0]].ID != "B" {
		t.Fatalf("FindStops(bravo) = %v, %v", got, err)
	}
}

func TestParseDeparture(t *testing.T) {
	now := time.Date(2026, 12, 1, 15, 0, 0, 0, time.UTC)
	got, err := ParseDeparture("08:30", now)
	if err != nil || FormatTime(got) != "2026-12-01 08:30" {
		t.Fatalf("time only: %s, %v", FormatTime(got), err)
	}
	got, err = ParseDeparture("2026-12-03 23:05:10", now)
	if err != nil || FormatTime(got) != "2026-12-03 23:05" {
		t.Fatalf("full: %s, %v", FormatTime(got), err)
	}
	if _, err := ParseDeparture("tomorrow", now); err == nil {
		t.Fatal("expected a parse error")
	}
}

// TestFrequenciesAndOvernight checks headway expansion and a trip running past midnight.
func TestFrequenciesAndOvernight(t *testing.T) {
	dir := t.TempDir()
	writeFeed(t, dir, map[string]string{
		"stops.txt":       "stop_id,stop_name\nA,Alpha\nB,Bravo\n",
		"trips.txt":       "route_id,service_id,trip_id\nr1,WK,F\nr2,WK,N\n",
		"calendar.txt":    "service_id,monday,tuesday,wednesday,thursday,friday,saturday,sunday,start_date,end_date\nWK,1,1,1,1,1,1,1,20261201,20261231\n",
		"frequencies.txt": "trip_id,start_time,end_time,headway_secs\nF,06:00:00,07:00:00,1200\n",
		"stop_times.txt":  "trip_id,arrival_time,departure_time,stop_id,stop_sequence\nF,00:00:00,00:00:00,A,1\nF,00:05:00,00:05:00,B,2\nN,24:50:00,24:50:00,A,1\nN,25:10:00,25:10:00,B,2\n",
	})
	tt, err := Load(dir)
	if err != nil {
		t.Fatal(err)
	}
	// Frequency template is replaced by 06:00, 06:20, 06:40 runs; N is an overnight run.
	if len(tt.Trips) != 4 {
		t.Fatalf("got %d trips, want 4", len(tt.Trips))
	}
	p := NewPlanner(tt, DefaultMinChange, DefaultMaxJourney)
	depart := dayNumber(time.Date(2026, 12, 1, 0, 0, 0, 0, time.UTC))*daySeconds + 6*3600 + 1
	j, err := p.Plan([]int32{0}, []int32{1}, depart)
	if err != nil || FormatClock(j.Arrive) != "06:25" {
		t.Fatalf("frequency: arrival %v, err %v", j, err)
	}
	// After 06:40 the next run is the overnight trip at 00:50 on Dec 2 -> 01:10.
	depart = dayNumber(time.Date(2026, 12, 1, 0, 0, 0, 0, time.UTC))*daySeconds + 6*3600 + 40*60 + 1
	j, err = p.Plan([]int32{0}, []int32{1}, depart)
	if err != nil || FormatTime(j.Arrive) != "2026-12-02 01:10" {
		t.Fatalf("overnight: arrival %v, err %v", j, err)
	}
}

// writeSyntheticFeed writes a big network: nRoutes two-way routes of
// stopsPerRoute random stops out of nStops, run every headway seconds from
// 05:00 to 23:00 on every day of December 2026.
func writeSyntheticFeed(t *testing.T, dir string, nStops, nRoutes, stopsPerRoute, headway int) {
	t.Helper()
	rng := rand.New(rand.NewSource(7))
	var stops, routes, trips, times, freqs strings.Builder
	stops.WriteString("stop_id,stop_name,stop_lat,stop_lon\n")
	for i := 0; i < nStops; i++ {
		fmt.Fprintf(&stops, "S%d,Stop %d,0,0\n", i, i)
	}
	routes.WriteString("route_id,route_short_name\n")
	trips.WriteString("route_id,service_id,trip_id\n")
	times.WriteString("trip_id,arrival_time,departure_time,stop_id,stop_sequence\n")
	freqs.WriteString("trip_id,start_time,end_time,headway_secs\n")
	for r := 0; r < nRoutes; r++ {
		fmt.Fprintf(&routes, "R%d,%d\n", r, r)
		seq := make([]int, stopsPerRoute)
		for k := range seq {
			seq[k] = rng.Intn(nStops)
		}
		for dir := 0; dir < 2; dir++ {
			id := fmt.Sprintf("R%d-%c", r, 'A'+dir)
			fmt.Fprintf(&trips, "R%d,WK,%s\n", r, id)
			fmt.Fprintf(&freqs, "%s,05:00:00,23:00:00,%d\n", id, headway)
			for k := 0; k < stopsPerRoute; k++ {
				pos := k
				if dir == 1 {
					pos = stopsPerRoute - 1 - k
				}
				tm := hms(int64(k * 120))
				fmt.Fprintf(&times, "%s,%s,%s,S%d,%d\n", id, tm, tm, seq[pos], k+1)
			}
		}
	}
	var cal strings.Builder
	cal.WriteString("service_id,monday,tuesday,wednesday,thursday,friday,saturday,sunday,start_date,end_date\n")
	cal.WriteString("WK,1,1,1,1,1,1,1,20261130,20261231\n")
	writeFeed(t, dir, map[string]string{
		"stops.txt":       stops.String(),
		"routes.txt":      routes.String(),
		"trips.txt":       trips.String(),
		"stop_times.txt":  times.String(),
		"frequencies.txt": freqs.String(),
		"calendar.txt":    cal.String(),
	})
}

// TestSyntheticCity loads and queries a big generated network. It is skipped
// unless BUSPLAN_SYNTH=1, because it writes a large feed.
func TestSyntheticCity(t *testing.T) {
	if os.Getenv("BUSPLAN_SYNTH") != "1" {
		t.Skip("set BUSPLAN_SYNTH=1 to run")
	}
	dir := t.TempDir()
	writeSyntheticFeed(t, dir, 3000, 600, 25, 600)
	start := time.Now()
	tt, err := Load(dir)
	if err != nil {
		t.Fatal(err)
	}
	t.Logf("load: %v; %d stops, %d bus runs, %d connections", time.Since(start), len(tt.Stops), len(tt.Trips), len(tt.conns))
	p := NewPlanner(tt, DefaultMinChange, DefaultMaxJourney)
	depart := dayNumber(time.Date(2026, 12, 15, 0, 0, 0, 0, time.UTC))*daySeconds + 8*3600
	rng := rand.New(rand.NewSource(3))
	const queries = 200
	reached := 0
	qstart := time.Now()
	for q := 0; q < queries; q++ {
		src := []int32{int32(rng.Intn(len(tt.Stops)))}
		dst := []int32{int32(rng.Intn(len(tt.Stops)))}
		if _, err := p.Plan(src, dst, depart); err == nil {
			reached++
		}
	}
	t.Logf("query: %v average over %d queries (%d journeys found)", time.Since(qstart)/queries, queries, reached)
}
