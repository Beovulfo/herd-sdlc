package planner_test

import (
	"errors"
	"fmt"
	"math/rand"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"

	"busplanner/internal/gtfs"
	"busplanner/internal/planner"
	"busplanner/internal/timetable"
)

const testDay = 20261201 // a Tuesday

var base = gtfs.ServiceDayStart(testDay, time.UTC)

type stopTime struct{ stop, arr, dep string }

type tripDef struct {
	id, route, service string
	stops              []stopTime
}

func at(stop string, h, m int) stopTime {
	s := fmt.Sprintf("%02d:%02d:00", h, m)
	return stopTime{stop, s, s}
}

func atSec(stop string, sec int) stopTime {
	s := fmt.Sprintf("%02d:%02d:%02d", sec/3600, sec%3600/60, sec%60)
	return stopTime{stop, s, s}
}

func untimed(stop string) stopTime { return stopTime{stop: stop} }

const defaultStops = "stop_id,stop_name\nA,Alpha\nB,Bravo\nC,Charlie\nM,Middle\n"

// buildIndex writes a GTFS feed to a temp dir, loads it and indexes it.
// extra overrides or adds files.
func buildIndex(t *testing.T, trips []tripDef, extra map[string]string) *timetable.Index {
	t.Helper()
	files := map[string]string{
		"agency.txt": "agency_id,agency_name,agency_url,agency_timezone\na,A,http://example.invalid,UTC\n",
		"routes.txt": "route_id,route_short_name,route_long_name,route_type\nR1,1,Line 1,3\nR2,2,Line 2,3\n",
		"stops.txt":  defaultStops,
		// ALL runs only on the test day, so the 24h search window cannot pick up
		// the same trips on the next morning. WK covers Monday and Tuesday for
		// the overnight test.
		"calendar.txt": "service_id,monday,tuesday,wednesday,thursday,friday,saturday,sunday,start_date,end_date\nALL,1,1,1,1,1,1,1,20261201,20261201\nWK,1,1,1,1,1,0,0,20261130,20261201\n",
	}
	var tb, stb strings.Builder
	tb.WriteString("route_id,service_id,trip_id\n")
	stb.WriteString("trip_id,arrival_time,departure_time,stop_id,stop_sequence\n")
	for _, tr := range trips {
		fmt.Fprintf(&tb, "%s,%s,%s\n", tr.route, tr.service, tr.id)
		for i, s := range tr.stops {
			fmt.Fprintf(&stb, "%s,%s,%s,%s,%d\n", tr.id, s.arr, s.dep, s.stop, i+1)
		}
	}
	files["trips.txt"] = tb.String()
	files["stop_times.txt"] = stb.String()
	for k, v := range extra {
		files[k] = v
	}
	dir := t.TempDir()
	for name, content := range files {
		if err := os.WriteFile(filepath.Join(dir, name), []byte(content), 0o644); err != nil {
			t.Fatal(err)
		}
	}
	f, _, err := gtfs.Load(dir)
	if err != nil {
		t.Fatal(err)
	}
	return timetable.NewIndex(f)
}

func plan(t *testing.T, ix *timetable.Index, from, to string, h, m int, minChange time.Duration) (*planner.Journey, error) {
	t.Helper()
	fr, err := ix.Resolve(from)
	if err != nil {
		t.Fatal(err)
	}
	tt, err := ix.Resolve(to)
	if err != nil {
		t.Fatal(err)
	}
	return planner.Plan(ix, planner.Request{
		From:      fr,
		To:        tt,
		Depart:    base + int64(h*3600+m*60),
		MinChange: int64(minChange / time.Second),
		Horizon:   24 * 3600,
	})
}

func wantArrival(t *testing.T, j *planner.Journey, err error, h, m int) {
	t.Helper()
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if got, want := j.Arrive-base, int64(h*3600+m*60); got != want {
		t.Fatalf("arrival = %02d:%02d, want %02d:%02d", got/3600, got%3600/60, h, m)
	}
}

func wantNoJourney(t *testing.T, err error) {
	t.Helper()
	if !errors.Is(err, planner.ErrNoJourney) {
		t.Fatalf("want ErrNoJourney, got %v", err)
	}
}

func TestDirectTrip(t *testing.T) {
	ix := buildIndex(t, []tripDef{
		{id: "T1", route: "R1", service: "ALL", stops: []stopTime{at("A", 8, 0), at("B", 8, 10)}},
	}, nil)
	j, err := plan(t, ix, "Alpha", "Bravo", 7, 59, 3*time.Minute)
	wantArrival(t, j, err, 8, 10)
	if len(j.Legs) != 1 {
		t.Fatalf("want 1 leg, got %d", len(j.Legs))
	}
	_, err = plan(t, ix, "Alpha", "Bravo", 8, 1, 3*time.Minute)
	wantNoJourney(t, err)
	if !strings.Contains(err.Error(), "no bus leaves") {
		t.Fatalf("unhelpful message: %v", err)
	}
}

func TestChangeNeedsMinimumTime(t *testing.T) {
	trips := []tripDef{
		{id: "T1", route: "R1", service: "ALL", stops: []stopTime{at("A", 8, 0), at("B", 8, 10)}},
		{id: "T2", route: "R2", service: "ALL", stops: []stopTime{at("B", 8, 12), at("C", 8, 20)}},
		{id: "T3", route: "R2", service: "ALL", stops: []stopTime{at("B", 8, 15), at("C", 8, 30)}},
	}
	ix := buildIndex(t, trips, nil)

	// 2 minutes between buses is too short for a 3-minute change: take T3.
	j, err := plan(t, ix, "Alpha", "Charlie", 7, 50, 3*time.Minute)
	wantArrival(t, j, err, 8, 30)

	// A 2-minute change is exactly enough: take T2.
	j, err = plan(t, ix, "Alpha", "Charlie", 7, 50, 2*time.Minute)
	wantArrival(t, j, err, 8, 20)
	if len(j.Legs) != 2 {
		t.Fatalf("want 2 legs, got %d", len(j.Legs))
	}

	// No minimum: T2.
	j, err = plan(t, ix, "Alpha", "Charlie", 7, 50, 0)
	wantArrival(t, j, err, 8, 20)
}

func TestBoardingAtOriginNeedsNoChangeTime(t *testing.T) {
	ix := buildIndex(t, []tripDef{
		{id: "T1", route: "R1", service: "ALL", stops: []stopTime{at("A", 8, 0), at("B", 8, 10)}},
	}, nil)
	j, err := plan(t, ix, "Alpha", "Bravo", 8, 0, 3*time.Minute)
	wantArrival(t, j, err, 8, 10)
}

func TestOvernightTripOfPreviousServiceDay(t *testing.T) {
	// Runs on Monday 30 Nov, departs 24:50 = 00:50 Tuesday.
	ix := buildIndex(t, []tripDef{
		{id: "T1", route: "R1", service: "WK", stops: []stopTime{at("A", 24, 50), at("B", 25, 10)}},
	}, nil)
	j, err := plan(t, ix, "Alpha", "Bravo", 0, 30, 3*time.Minute)
	wantArrival(t, j, err, 1, 10)
}

func TestCalendarExceptionRemovesService(t *testing.T) {
	ix := buildIndex(t, []tripDef{
		{id: "T1", route: "R1", service: "WK", stops: []stopTime{at("A", 8, 0), at("B", 8, 10)}},
	}, map[string]string{
		"calendar_dates.txt": "service_id,date,exception_type\nWK,20261201,2\n",
	})
	_, err := plan(t, ix, "Alpha", "Bravo", 7, 0, 3*time.Minute)
	wantNoJourney(t, err)
}

func TestWeekdayCalendar(t *testing.T) {
	// WK runs Monday to Friday only; the test day is Tuesday so this works.
	// Use a Saturday-only service to check that it does not run on a Tuesday.
	ix := buildIndex(t, []tripDef{
		{id: "T1", route: "R1", service: "WK", stops: []stopTime{at("A", 8, 0), at("B", 8, 10)}},
	}, map[string]string{
		"calendar.txt": "service_id,monday,tuesday,wednesday,thursday,friday,saturday,sunday,start_date,end_date\nWK,0,0,0,0,0,1,1,20260101,20271231\n",
	})
	_, err := plan(t, ix, "Alpha", "Bravo", 7, 0, 3*time.Minute)
	wantNoJourney(t, err)
}

func TestFrequencyBasedService(t *testing.T) {
	ix := buildIndex(t, []tripDef{
		{id: "T1", route: "R1", service: "ALL", stops: []stopTime{at("A", 8, 0), at("B", 8, 10)}},
	}, map[string]string{
		"frequencies.txt": "trip_id,start_time,end_time,headway_secs\nT1,08:00:00,09:00:00,600\n",
	})
	// Runs leave A at 08:00, 08:10, ...; from 08:05 the next one is 08:10.
	j, err := plan(t, ix, "Alpha", "Bravo", 8, 5, 3*time.Minute)
	wantArrival(t, j, err, 8, 20)
}

func TestInterpolatesUntimedStops(t *testing.T) {
	ix := buildIndex(t, []tripDef{
		{id: "T1", route: "R1", service: "ALL", stops: []stopTime{at("A", 8, 0), untimed("M"), at("B", 8, 20)}},
	}, nil)
	j, err := plan(t, ix, "Alpha", "Middle", 7, 59, 3*time.Minute)
	wantArrival(t, j, err, 8, 10)
}

func TestDisconnectedNetwork(t *testing.T) {
	ix := buildIndex(t, []tripDef{
		{id: "T1", route: "R1", service: "ALL", stops: []stopTime{at("A", 8, 0), at("B", 8, 10)}},
		{id: "T2", route: "R2", service: "ALL", stops: []stopTime{at("C", 8, 0), at("M", 8, 10)}},
	}, nil)
	_, err := plan(t, ix, "Alpha", "Charlie", 7, 0, 3*time.Minute)
	wantNoJourney(t, err)
	if !strings.Contains(err.Error(), "separate parts") {
		t.Fatalf("unhelpful message: %v", err)
	}
}

func TestTooTightOnlyWithChangeTime(t *testing.T) {
	ix := buildIndex(t, []tripDef{
		{id: "T1", route: "R1", service: "ALL", stops: []stopTime{at("A", 8, 0), at("B", 8, 10)}},
		{id: "T2", route: "R2", service: "ALL", stops: []stopTime{at("B", 8, 11), at("C", 8, 20)}},
	}, nil)
	_, err := plan(t, ix, "Alpha", "Charlie", 7, 0, 3*time.Minute)
	wantNoJourney(t, err)
	if !strings.Contains(err.Error(), "less than 3 min") {
		t.Fatalf("message should blame the change time: %v", err)
	}
}

func TestSameStopIsRejected(t *testing.T) {
	ix := buildIndex(t, []tripDef{
		{id: "T1", route: "R1", service: "ALL", stops: []stopTime{at("A", 8, 0), at("B", 8, 10)}},
	}, nil)
	_, err := plan(t, ix, "Alpha", "Alpha", 7, 0, 3*time.Minute)
	if !errors.Is(err, planner.ErrSameStop) {
		t.Fatalf("want ErrSameStop, got %v", err)
	}
}

func TestUnknownStopSuggestsNames(t *testing.T) {
	ix := buildIndex(t, []tripDef{
		{id: "T1", route: "R1", service: "ALL", stops: []stopTime{at("A", 8, 0), at("B", 8, 10)}},
	}, nil)
	_, err := ix.Resolve("Bravoo")
	if err == nil || !strings.Contains(err.Error(), "Bravo") {
		t.Fatalf("want suggestion of Bravo, got %v", err)
	}
}

// bruteTrip is a trip in the randomized comparison; times are seconds of the day.
type bruteTrip struct {
	stops []int
	times []int
}

// brute computes earliest arrival by a fixpoint over stops, with no shared code
// with the scan: at[s] is the earliest time one can be at s and still change.
func brute(raw []bruteTrip, nStops, from, to, depart, minChange int) (int, bool) {
	const inf = 1 << 40
	at := make([]int, nStops)
	for i := range at {
		at[i] = inf
	}
	at[from] = depart
	for changed := true; changed; {
		changed = false
		for _, tr := range raw {
			boarded := false
			for i, s := range tr.stops {
				if !boarded {
					if at[s] == inf {
						continue
					}
					buffer := minChange
					if s == from {
						buffer = 0
					}
					if tr.times[i] >= at[s]+buffer {
						boarded = true
					}
					continue
				}
				if tr.times[i] < at[s] {
					at[s] = tr.times[i]
					changed = true
				}
			}
		}
	}
	if at[to] == inf {
		return 0, false
	}
	return at[to], true
}

// checkJourney verifies that every leg follows a real trip and that changes respect the minimum.
func checkJourney(t *testing.T, ix *timetable.Index, j *planner.Journey, raw []bruteTrip, depart, minChange int) {
	t.Helper()
	ids := ix.Feed.StopIDs
	var prev *planner.Leg
	for i := range j.Legs {
		l := j.Legs[i]
		var k int
		if _, err := fmt.Sscanf(ix.Feed.Trips[l.Trip].ID, "T%d", &k); err != nil {
			t.Fatal(err)
		}
		bt := raw[k]
		pf, pt := -1, -1
		for p, s := range bt.stops {
			if pf < 0 && ids[l.From] == fmt.Sprintf("S%d", s) {
				pf = p
			}
		}
		for p := pf + 1; pf >= 0 && p < len(bt.stops); p++ {
			if ids[l.To] == fmt.Sprintf("S%d", bt.stops[p]) {
				pt = p
				break
			}
		}
		if pf < 0 || pt < 0 || int64(bt.times[pf]) != l.Dep-base || int64(bt.times[pt]) != l.Arr-base {
			t.Fatalf("leg %d does not match trip %s timetable", i, ix.Feed.Trips[l.Trip].ID)
		}
		if prev == nil {
			if l.Dep < base+int64(depart) {
				t.Fatalf("first leg departs before the requested time")
			}
		} else {
			if l.From != prev.To {
				t.Fatalf("legs %d and %d do not connect", i-1, i)
			}
			if l.Trip == prev.Trip {
				t.Fatalf("leg %d re-boards the same trip", i)
			}
			if l.Dep-prev.Arr < int64(minChange) {
				t.Fatalf("change at leg %d gives %ds, need %ds", i, l.Dep-prev.Arr, minChange)
			}
		}
		prev = &j.Legs[i]
	}
}

func TestMatchesBruteForce(t *testing.T) {
	rng := rand.New(rand.NewSource(42))
	const nStops = 6
	stopsCSV := "stop_id,stop_name\n"
	for s := 0; s < nStops; s++ {
		stopsCSV += fmt.Sprintf("S%d,Stop %d\n", s, s)
	}
	for iter := 0; iter < 200; iter++ {
		var defs []tripDef
		var raw []bruteTrip
		nTrips := 3 + rng.Intn(10)
		for k := 0; k < nTrips; k++ {
			n := 2 + rng.Intn(4)
			perm := rng.Perm(nStops)[:n]
			tm := 7*3600 + rng.Intn(120)*60
			times := make([]int, n)
			def := tripDef{id: fmt.Sprintf("T%d", k), route: "R1", service: "ALL"}
			for i, s := range perm {
				if i > 0 {
					tm += (2 + rng.Intn(11)) * 60
				}
				times[i] = tm
				def.stops = append(def.stops, atSec(fmt.Sprintf("S%d", s), tm))
			}
			defs = append(defs, def)
			raw = append(raw, bruteTrip{stops: perm, times: times})
		}
		ix := buildIndex(t, defs, map[string]string{"stops.txt": stopsCSV})

		for q := 0; q < 20; q++ {
			from, to := rng.Intn(nStops), rng.Intn(nStops)
			if from == to {
				continue
			}
			depart := 7*3600 + rng.Intn(3600)
			minChange := []int{0, 60, 180, 300}[rng.Intn(4)]
			want, ok := brute(raw, nStops, from, to, depart, minChange)

			fi, ti := ix.Feed.StopIndex[fmt.Sprintf("S%d", from)], ix.Feed.StopIndex[fmt.Sprintf("S%d", to)]
			j, err := planner.Plan(ix, planner.Request{
				From: []int32{fi}, To: []int32{ti},
				Depart: base + int64(depart), MinChange: int64(minChange), Horizon: 24 * 3600,
			})
			if !ok {
				if !errors.Is(err, planner.ErrNoJourney) {
					t.Fatalf("iter %d q %d: brute finds no journey, planner returned %v", iter, q, err)
				}
				continue
			}
			if err != nil {
				t.Fatalf("iter %d q %d: brute arrives at %d, planner error: %v", iter, q, want, err)
			}
			if got := int(j.Arrive - base); got != want {
				t.Fatalf("iter %d q %d: planner arrives %d, brute %d", iter, q, got, want)
			}
			checkJourney(t, ix, j, raw, depart, minChange)
		}
	}
}
