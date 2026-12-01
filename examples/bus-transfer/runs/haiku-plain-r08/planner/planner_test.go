package planner

import (
	"errors"
	"fmt"
	"math/rand"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"
)

func writeFeed(t testing.TB, files map[string]string) string {
	t.Helper()
	dir := t.TempDir()
	for name, body := range files {
		if err := os.WriteFile(filepath.Join(dir, name), []byte(body), 0o644); err != nil {
			t.Fatal(err)
		}
	}
	return dir
}

func mustLoad(t testing.TB, files map[string]string) *Network {
	t.Helper()
	n, _, err := Load(writeFeed(t, files), Options{})
	if err != nil {
		t.Fatal(err)
	}
	return n
}

func mustDay(t testing.TB, s string) int32 {
	t.Helper()
	d, err := ParseDate(s)
	if err != nil {
		t.Fatal(err)
	}
	return d
}

func mustClock(t testing.TB, s string) int32 {
	t.Helper()
	c, err := ParseClock(s)
	if err != nil {
		t.Fatal(err)
	}
	return c
}

func plan(t testing.TB, n *Network, from, to, date, depart string, minChange int32) (*Journey, error) {
	t.Helper()
	return n.Plan(Query{From: from, To: to, Day: mustDay(t, date), Depart: mustClock(t, depart), MinChange: minChange})
}

// baseFeed: Alpha(A) -T1-> Beta(B) -> Gamma(C) at 08:20. Route 2 leaves Gamma
// at 08:22 (T2) and 08:25 (T3), reaching Delta(D) at 08:30 and 08:33.
// Gamma North (C2) is about 111 m north of Gamma. Island (E) is unconnected.
// T9 runs only on 2026-11-30 and goes after midnight.
func baseFeed() map[string]string {
	return map[string]string{
		"stops.txt": `stop_id,stop_name,stop_lat,stop_lon
A,Alpha,50.0000,4.0000
B,Beta,50.0000,4.0090
C,Gamma,50.0000,4.0180
C2,Gamma North,50.0010,4.0180
D,Delta,50.0000,4.0270
E,Island,50.5000,4.5000
`,
		"routes.txt": `route_id,route_short_name,route_long_name
R1,1,Alpha - Gamma
R2,2,Gamma - Delta
`,
		"calendar.txt": `service_id,monday,tuesday,wednesday,thursday,friday,saturday,sunday,start_date,end_date
WD,1,1,1,1,1,1,1,20261101,20261231
`,
		"calendar_dates.txt": `service_id,date,exception_type
NIGHT,20261130,1
`,
		"trips.txt": `route_id,service_id,trip_id,trip_headsign
R1,WD,T1,Gamma
R2,WD,T2,Delta
R2,WD,T3,Delta
R1,NIGHT,T9,Alpha
`,
		"stop_times.txt": `trip_id,arrival_time,departure_time,stop_id,stop_sequence
T1,08:00:00,08:00:00,A,1
T1,08:10:00,08:10:00,B,2
T1,08:20:00,08:20:00,C,3
T2,08:22:00,08:22:00,C,1
T2,08:30:00,08:30:00,D,2
T3,08:25:00,08:25:00,C,1
T3,08:33:00,08:33:00,D,2
T9,24:40:00,24:40:00,A,1
T9,25:10:00,25:10:00,D,2
`,
	}
}

func TestMinChangeBoundary(t *testing.T) {
	n := mustLoad(t, baseFeed())

	// Arriving at Gamma at 08:20 with a 3-minute change, the 08:22 bus is too
	// soon, so the rider takes 08:25 to Delta and arrives at 08:33.
	j, err := plan(t, n, "A", "D", "2026-12-01", "08:00", 180)
	if err != nil {
		t.Fatal(err)
	}
	if j.Arrive != mustClock(t, "08:33") {
		t.Fatalf("3-min change: arrive %s, want 08:33", FormatClock(j.Arrive))
	}
	if len(j.Legs) != 2 || j.Legs[0].Route != "1" || j.Legs[1].Route != "2" || j.Legs[1].TripID != "T3" {
		t.Fatalf("3-min change: wrong legs: %+v", j.Legs)
	}
	if j.Transfers != 1 {
		t.Fatalf("transfers = %d, want 1", j.Transfers)
	}

	// With a 2-minute change, the 08:22 bus is exactly on time.
	j, err = plan(t, n, "A", "D", "2026-12-01", "08:00", 120)
	if err != nil {
		t.Fatal(err)
	}
	if j.Arrive != mustClock(t, "08:30") || j.Legs[1].TripID != "T2" {
		t.Fatalf("2-min change: got arrive %s trip %s, want 08:30 via T2", FormatClock(j.Arrive), j.Legs[1].TripID)
	}

	// A 6-minute change allowance rules out both connections.
	_, err = plan(t, n, "A", "D", "2026-12-01", "08:00", 360)
	var nj *NoJourneyError
	if !errors.As(err, &nj) {
		t.Fatalf("6-min change: want NoJourneyError, got %v", err)
	}
	if !strings.Contains(nj.Reason, "6-minute") || !strings.Contains(nj.Reason, "08:30") {
		t.Fatalf("6-min change: unhelpful reason: %q", nj.Reason)
	}
}

func TestWalkingTransferCountsWalkTime(t *testing.T) {
	// Walking Gamma -> Gamma North takes 86 s. After a 3-min change the rider
	// is ready at 08:24:26, so a bus at 08:24:30 is catchable but one at 08:24:00 is not.
	for _, tc := range []struct {
		dep, wantArrive string
		wantWalk        bool
	}{
		{"08:24:30", "08:31", true},
		{"08:24:00", "08:33", false},
	} {
		f := baseFeed()
		f["trips.txt"] += "R2,WD,T4,Delta\n"
		f["stop_times.txt"] += fmt.Sprintf("T4,%s,%s,C2,1\nT4,08:31:00,08:31:00,D,2\n", tc.dep, tc.dep)
		n := mustLoad(t, f)
		j, err := plan(t, n, "A", "D", "2026-12-01", "08:00", 180)
		if err != nil {
			t.Fatal(err)
		}
		if j.Arrive != mustClock(t, tc.wantArrive) {
			t.Fatalf("T4 at %s: arrive %s, want %s", tc.dep, FormatClock(j.Arrive), tc.wantArrive)
		}
		hasWalk := len(j.Legs) == 3 && j.Legs[1].Mode == ModeWalk && j.Legs[2].From == "Gamma North"
		if hasWalk != tc.wantWalk {
			t.Fatalf("T4 at %s: walk transfer used = %v, want %v; legs %+v", tc.dep, hasWalk, tc.wantWalk, j.Legs)
		}
	}
}

func TestAfterMidnightService(t *testing.T) {
	// T9 runs on the service day 2026-11-30 and reaches Delta at 25:10, which
	// is 01:10 on 2026-12-01. A query for 00:10 on 12-01 must find it.
	n := mustLoad(t, baseFeed())
	j, err := plan(t, n, "A", "D", "2026-12-01", "00:10", 180)
	if err != nil {
		t.Fatal(err)
	}
	if j.Depart != mustClock(t, "00:40") || j.Arrive != mustClock(t, "01:10") {
		t.Fatalf("got depart %s arrive %s, want 00:40 and 01:10", FormatClock(j.Depart), FormatClock(j.Arrive))
	}
	if len(j.Legs) != 1 || j.Legs[0].TripID != "T9" {
		t.Fatalf("wrong legs: %+v", j.Legs)
	}
}

func TestNoBusesOnDate(t *testing.T) {
	f := baseFeed()
	f["calendar.txt"] = "service_id,monday,tuesday,wednesday,thursday,friday,saturday,sunday,start_date,end_date\nWD,1,1,1,1,1,0,0,20261101,20261231\n"
	n := mustLoad(t, f)
	_, err := plan(t, n, "A", "D", "2026-11-29", "08:00", 180) // a Sunday
	if err == nil || !strings.Contains(err.Error(), "No buses run on 2026-11-29") {
		t.Fatalf("want 'No buses run' error, got %v", err)
	}
}

func TestOutsideTimetablePeriod(t *testing.T) {
	n := mustLoad(t, baseFeed())
	_, err := plan(t, n, "A", "D", "2027-01-05", "08:00", 180)
	if err == nil || !strings.Contains(err.Error(), "outside the timetable period") {
		t.Fatalf("want period error, got %v", err)
	}
}

func TestDisconnectedStops(t *testing.T) {
	n := mustLoad(t, baseFeed())
	_, err := plan(t, n, "A", "E", "2026-12-01", "08:00", 180)
	if err == nil || !strings.Contains(err.Error(), "no bus route or walking link connects") {
		t.Fatalf("want disconnected error, got %v", err)
	}
}

func TestLastBusAlreadyGone(t *testing.T) {
	n := mustLoad(t, baseFeed())
	_, err := plan(t, n, "A", "D", "2026-12-01", "23:00", 180)
	if err == nil || !strings.Contains(err.Error(), "The last bus from Alpha on 2026-12-01 leaves at 08:00") {
		t.Fatalf("want last-bus error, got %v", err)
	}
}

func TestFrequencyBasedTrip(t *testing.T) {
	f := baseFeed()
	f["trips.txt"] += "R1,WD,T5,Gamma\n"
	f["stop_times.txt"] += "T5,08:00:00,08:00:00,A,1\nT5,08:10:00,08:10:00,D,2\n"
	f["frequencies.txt"] = "trip_id,start_time,end_time,headway_secs\nT5,09:00:00,10:00:00,1200\n"
	n := mustLoad(t, f)
	// Runs leave Alpha at 09:00, 09:20 and 09:40. From 09:05 the 09:20 run is next.
	j, err := plan(t, n, "A", "D", "2026-12-01", "09:05", 180)
	if err != nil {
		t.Fatal(err)
	}
	if j.Arrive != mustClock(t, "09:30") || len(j.Legs) != 1 || j.Legs[0].TripID != "T5@33600" {
		t.Fatalf("got arrive %s legs %+v, want 09:30 on T5@33600", FormatClock(j.Arrive), j.Legs)
	}
}

func TestSameAndUnknownStops(t *testing.T) {
	n := mustLoad(t, baseFeed())
	if _, err := plan(t, n, "A", "A", "2026-12-01", "08:00", 180); err == nil || !strings.Contains(err.Error(), "same stop") {
		t.Fatalf("same stop: got %v", err)
	}
	_, err := plan(t, n, "Zzz", "D", "2026-12-01", "08:00", 180)
	var ns *NoStopError
	if !errors.As(err, &ns) {
		t.Fatalf("unknown stop: want NoStopError, got %v", err)
	}
	_, err = plan(t, n, "alp", "D", "2026-12-01", "08:00", 180)
	if !errors.As(err, &ns) || len(ns.Suggestions) == 0 || ns.Suggestions[0] != "Alpha" {
		t.Fatalf("partial name: want suggestion Alpha, got %v", err)
	}
}

func TestStopNameMatchesAllPlatforms(t *testing.T) {
	// Two platforms named Alpha; the bus starts from the second one.
	f := baseFeed()
	f["stops.txt"] += "A2,Alpha,50.0000,4.0000\n"
	f["trips.txt"] += "R1,WD,T6,Gamma\n"
	f["stop_times.txt"] += "T6,07:50:00,07:50:00,A2,1\nT6,08:05:00,08:05:00,C,2\n"
	n := mustLoad(t, f)
	j, err := plan(t, n, "Alpha", "Gamma", "2026-12-01", "07:45", 180)
	if err != nil {
		t.Fatal(err)
	}
	if j.Arrive != mustClock(t, "08:05") || j.Legs[0].FromID != "A2" {
		t.Fatalf("got arrive %s from %s, want 08:05 from A2", FormatClock(j.Arrive), j.Legs[0].FromID)
	}
}

// referenceEarliest is the reference implementation for the differential test.
// It applies the same rules as search but by plain fixpoint iteration over every
// trip. It is far too slow for large networks but simple enough to trust.
func referenceEarliest(n *Network, origins, dests []int32, day, depart, minChange int32) (int32, bool) {
	S := len(n.Stops)
	ready := make([]int32, S)
	destWalk := make([]int32, S)
	for i := range ready {
		ready[i], destWalk[i] = inf, -1
	}
	for _, d := range dests {
		destWalk[d] = 0
		for e := n.footOff[d]; e < n.footOff[d+1]; e++ {
			x, w := n.footTo[e], n.footSec[e]
			if destWalk[x] < 0 || w < destWalk[x] {
				destWalk[x] = w
			}
		}
	}
	best := inf
	for _, o := range origins {
		ready[o] = depart
		if destWalk[o] >= 0 && depart+destWalk[o] < best {
			best = depart + destWalk[o]
		}
	}
	for _, o := range origins {
		for e := n.footOff[o]; e < n.footOff[o+1]; e++ {
			x := n.footTo[e]
			if depart+n.footSec[e] < ready[x] {
				ready[x] = depart + n.footSec[e]
			}
		}
	}
	changed := true
	for changed {
		changed = false
		for ti := range n.Trips {
			tr := n.Trips[ti]
			for k := int32(-1); k <= 0; k++ {
				if !n.runs(tr.Service, day+k) {
					continue
				}
				boarded := false
				for p := tr.Off; p+1 < tr.End; p++ {
					dep := n.depT[p] + k*secondsPerDay
					arr := n.arrT[p+1] + k*secondsPerDay
					if !boarded && ready[n.stopSeq[p]] <= dep {
						boarded = true
					}
					if !boarded {
						continue
					}
					to := n.stopSeq[p+1]
					if destWalk[to] >= 0 && arr+destWalk[to] < best {
						best = arr + destWalk[to]
					}
					r := arr + minChange
					if r < ready[to] {
						ready[to] = r
						changed = true
						for e := n.footOff[to]; e < n.footOff[to+1]; e++ {
							x := n.footTo[e]
							if rw := r + n.footSec[e]; rw < ready[x] {
								ready[x] = rw
								changed = true
							}
						}
					}
				}
			}
		}
	}
	return best, best < inf
}

// checkJourney verifies internal consistency: legs are contiguous in time, and
// every bus after the first is boarded after the rider is ready.
func checkJourney(t *testing.T, j *Journey, minChange int32) {
	t.Helper()
	if len(j.Legs) == 0 {
		t.Fatal("journey with no legs")
	}
	if j.Depart != j.Legs[0].Depart || j.Arrive != j.Legs[len(j.Legs)-1].Arrive {
		t.Fatalf("journey times disagree with legs: %+v", j)
	}
	var lastBusArrive int32 = -1
	var walkSum int32
	for i, l := range j.Legs {
		if l.Arrive < l.Depart {
			t.Fatalf("leg %d goes back in time: %+v", i, l)
		}
		if i > 0 && j.Legs[i-1].Arrive > l.Depart {
			t.Fatalf("leg %d starts before the previous one ends: %+v", i, j.Legs)
		}
		if l.Mode == ModeWalk {
			walkSum += l.Arrive - l.Depart
			continue
		}
		if lastBusArrive >= 0 && l.Depart-lastBusArrive < minChange+walkSum {
			t.Fatalf("leg %d boards %d s after alighting, need %d s: %+v", i, l.Depart-lastBusArrive, minChange+walkSum, j.Legs)
		}
		lastBusArrive = l.Arrive
		walkSum = 0
	}
}

func randomFeed(rng *rand.Rand) map[string]string {
	nStops := 3 + rng.Intn(12)
	var stops strings.Builder
	stops.WriteString("stop_id,stop_name,stop_lat,stop_lon\n")
	for i := 0; i < nStops; i++ {
		// Names repeat sometimes, so some queries match several stops.
		fmt.Fprintf(&stops, "S%d,N%d,%.6f,%.6f\n", i, rng.Intn(nStops/2+1), 50+rng.Float64()*0.01, 4+rng.Float64()*0.015)
	}
	var trips, stopTimes strings.Builder
	trips.WriteString("route_id,service_id,trip_id,trip_headsign\n")
	stopTimes.WriteString("trip_id,arrival_time,departure_time,stop_id,stop_sequence\n")
	nTrips := 2 + rng.Intn(25)
	for i := 0; i < nTrips; i++ {
		svc := "A"
		if rng.Intn(2) == 0 {
			svc = "B"
		}
		fmt.Fprintf(&trips, "R%d,%s,T%d,H\n", rng.Intn(4), svc, i)
		tm := rng.Intn(90000)
		prev := -1
		nSeq := 2 + rng.Intn(5)
		for k := 0; k < nSeq; k++ {
			s := rng.Intn(nStops)
			for s == prev && nStops > 1 {
				s = rng.Intn(nStops)
			}
			prev = s
			arr := tm
			dep := arr + rng.Intn(60)
			fmt.Fprintf(&stopTimes, "T%d,%s,%s,S%d,%d\n", i, clockString(arr), clockString(dep), s, k+1)
			tm = dep + 60 + rng.Intn(900)
		}
	}
	var cal, calDates strings.Builder
	cal.WriteString("service_id,monday,tuesday,wednesday,thursday,friday,saturday,sunday,start_date,end_date\n")
	cal.WriteString("A,1,1,1,1,1,1,1,20261124,20261206\n")
	calDates.WriteString("service_id,date,exception_type\n")
	for d := 0; d < 13; d++ { // 2026-11-24 .. 2026-12-06
		if rng.Intn(10) < 4 {
			day := time.Date(2026, 11, 24+d, 0, 0, 0, 0, time.UTC)
			fmt.Fprintf(&calDates, "B,%s,1\n", day.Format("20060102"))
		}
	}
	return map[string]string{
		"stops.txt":          stops.String(),
		"trips.txt":          trips.String(),
		"stop_times.txt":     stopTimes.String(),
		"calendar.txt":       cal.String(),
		"calendar_dates.txt": calDates.String(),
	}
}

func clockString(s int) string {
	return fmt.Sprintf("%02d:%02d:%02d", s/3600, s%3600/60, s%60)
}

// TestMatchesReference compares the planner with the slow reference on random
// timetables, including after-midnight times, repeated stop names, several
// services and walking transfers.
func TestMatchesReference(t *testing.T) {
	rng := rand.New(rand.NewSource(42))
	dayBase := mustDay(t, "2026-11-26")
	changes := []int32{0, 60, 120, 180, 300}
	checked, found := 0, 0
	for iter := 0; iter < 300; iter++ {
		dir := writeFeed(t, randomFeed(rng))
		n, _, err := Load(dir, Options{MaxWalkM: 900})
		if err != nil {
			t.Fatal(err)
		}
		for q := 0; q < 15; q++ {
			pick := func() string {
				s := n.Stops[rng.Intn(len(n.Stops))]
				if rng.Intn(2) == 0 {
					return s.ID
				}
				return s.Name
			}
			from, to := pick(), pick()
			day := dayBase + int32(rng.Intn(9))
			depart := int32(rng.Intn(90000))
			minChange := changes[rng.Intn(len(changes))]
			origins, _ := n.resolve("origin", from)
			dests, _ := n.resolve("destination", to)
			overlap := false
			for _, o := range origins {
				for _, d := range dests {
					overlap = overlap || o == d
				}
			}
			if overlap {
				continue
			}
			want, ok := referenceEarliest(n, origins, dests, day, depart, minChange)
			j, err := n.Plan(Query{From: from, To: to, Day: day, Depart: depart, MinChange: minChange})
			checked++
			if ok {
				found++
				if err != nil {
					t.Fatalf("feed %d query %d: reference arrives %s, planner error %v", iter, q, FormatClock(want), err)
				}
				if j.Arrive != want {
					t.Fatalf("feed %d query %d (%s->%s day %s depart %s change %d): planner arrives %s, reference %s",
						iter, q, from, to, FormatDate(day), FormatClock(depart), minChange, FormatClock(j.Arrive), FormatClock(want))
				}
				checkJourney(t, j, minChange)
			} else if err == nil {
				t.Fatalf("feed %d query %d: planner found a journey arriving %s but reference finds none", iter, q, FormatClock(j.Arrive))
			}
		}
	}
	if found < 100 {
		t.Fatalf("only %d of %d random queries had a journey; test is too weak", found, checked)
	}
	t.Logf("%d random queries, %d with journeys, all match the reference", checked, found)
}
