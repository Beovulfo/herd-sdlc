package journey

import (
	"errors"
	"fmt"
	"math/rand"
	"testing"

	"busplan/internal/gtfs"
)

const (
	wednesday = 20261202
	tuesday   = 20261201
)

func exampleTimetable(t testing.TB) *Timetable {
	t.Helper()
	feed, err := gtfs.Load("../../testdata/example")
	if err != nil {
		t.Fatal(err)
	}
	return Build(feed)
}

func at(t testing.TB, s string) int32 {
	t.Helper()
	v, err := gtfs.ParseTime(s)
	if err != nil {
		t.Fatal(err)
	}
	return v
}

func plan(t *testing.T, tt *Timetable, from, to string, date int, depart string, minTransfer int32) (*Journey, error) {
	t.Helper()
	o, err := tt.FindStops(from)
	if err != nil {
		t.Fatal(err)
	}
	d, err := tt.FindStops(to)
	if err != nil {
		t.Fatal(err)
	}
	return NewPlanner(tt).Plan(Request{
		Origins: o, Destinations: d, FromName: from, ToName: to,
		Date: date, Depart: at(t, depart), MinTransfer: minTransfer,
	})
}

func wantCode(t *testing.T, err error, code Code) {
	t.Helper()
	var je *Error
	if !errors.As(err, &je) {
		t.Fatalf("want error code %d, got %v", code, err)
	}
	if je.Code != code {
		t.Fatalf("want error code %d, got %d (%s)", code, je.Code, je.Message)
	}
	t.Log(je.Message)
}

func TestDirectBusIsEarliest(t *testing.T) {
	tt := exampleTimetable(t)
	j, err := plan(t, tt, "Central", "Hospital", wednesday, "08:00:00", 180)
	if err != nil {
		t.Fatal(err)
	}
	if j.Arrival != at(t, "08:25") || len(j.Legs) != 1 || j.Legs[0].Route != "12" {
		t.Fatalf("want direct route 12 arriving 08:25, got %+v", j)
	}
}

func TestChangeAtMarket(t *testing.T) {
	tt := exampleTimetable(t)
	j, err := plan(t, tt, "Central", "Airport", wednesday, "08:00:00", 180)
	if err != nil {
		t.Fatal(err)
	}
	if j.Arrival != at(t, "08:45") || len(j.Legs) != 2 {
		t.Fatalf("want 2 legs arriving 08:45, got %+v", j)
	}
	if j.Legs[0].To != "Market" || j.Legs[1].From != "Market" || j.Legs[1].Route != "7" {
		t.Fatalf("want change at Market onto route 7, got %+v", j.Legs)
	}
}

func TestMinimumChangeTimeBoundary(t *testing.T) {
	tt := exampleTimetable(t)
	// Route 12 reaches Market at 08:10 and Hospital at 08:25; route 7 leaves
	// Market at 08:14 and Hospital at 08:30. With 5 minutes the change at
	// Market (4 min) is too short, so the change has to be at Hospital.
	j, err := plan(t, tt, "Central", "Airport", wednesday, "08:00:00", 300)
	if err != nil {
		t.Fatal(err)
	}
	if j.Arrival != at(t, "08:45") || j.Legs[0].To != "Hospital" {
		t.Fatalf("want change at Hospital, arrival 08:45, got %+v", j)
	}
	// Six minutes rules out both changes.
	_, err = plan(t, tt, "Central", "Airport", wednesday, "08:00:00", 360)
	wantCode(t, err, CodeNoJourney)
}

func TestFrequencyRunsAreUsed(t *testing.T) {
	tt := exampleTimetable(t)
	// Route 12 at 08:00 is missed; the frequent run at 08:10 is the next one.
	j, err := plan(t, tt, "Central", "Hospital", wednesday, "08:05:00", 180)
	if err != nil {
		t.Fatal(err)
	}
	if j.Arrival != at(t, "08:50") || len(j.Legs) != 1 {
		t.Fatalf("want arrival 08:50 on one bus, got %+v", j)
	}
	if j.Legs[0].Dep != at(t, "08:10") {
		t.Fatalf("want departure 08:10, got %s", FormatTime(j.Legs[0].Dep))
	}
}

func TestOvernightTripOnPreviousServiceDay(t *testing.T) {
	tt := exampleTimetable(t)
	// The night bus leaves Night Stop at 25:10 on Tuesday's service, which is
	// 01:10 on Wednesday. Asking at 23:00 on Tuesday finds it, arriving 25:40.
	j, err := plan(t, tt, "Night Stop", "Central", tuesday, "23:00:00", 180)
	if err != nil {
		t.Fatal(err)
	}
	if j.Departure != at(t, "25:10") || j.Arrival != at(t, "25:40") {
		t.Fatalf("want 25:10 -> 25:40, got %s -> %s", FormatTime(j.Departure), FormatTime(j.Arrival))
	}
	// Asking on Wednesday at 00:30 finds the same run from Tuesday's service.
	j, err = plan(t, tt, "Night Stop", "Central", wednesday, "00:30:00", 180)
	if err != nil {
		t.Fatal(err)
	}
	if j.Departure != at(t, "01:10") || j.Arrival != at(t, "01:40") {
		t.Fatalf("want 01:10 -> 01:40 (+1d), got %s -> %s", FormatTime(j.Departure), FormatTime(j.Arrival))
	}
}

func TestSameStop(t *testing.T) {
	tt := exampleTimetable(t)
	_, err := plan(t, tt, "Central", "Central", wednesday, "08:00:00", 180)
	wantCode(t, err, CodeSameStop)
}

func TestNotConnected(t *testing.T) {
	tt := exampleTimetable(t)
	_, err := plan(t, tt, "Central", "Island", wednesday, "08:00:00", 180)
	wantCode(t, err, CodeNotConnected)
}

func TestNoServiceOnDate(t *testing.T) {
	tt := exampleTimetable(t)
	_, err := plan(t, tt, "Central", "Hospital", 20250602, "08:00:00", 180)
	wantCode(t, err, CodeNoServiceOnDate)
}

func TestNoDeparturesAfterTime(t *testing.T) {
	tt := exampleTimetable(t)
	_, err := plan(t, tt, "Central", "Hospital", wednesday, "23:59:00", 180)
	wantCode(t, err, CodeNoDeparturesAfter)
}

func TestCalendarExceptionRemovesService(t *testing.T) {
	tt := exampleTimetable(t)
	// 25 December is removed from the weekday service by calendar_dates.txt,
	// and the only other service does not leave Central.
	_, err := plan(t, tt, "Central", "Hospital", 20261225, "06:00:00", 180)
	wantCode(t, err, CodeNoDeparturesAfter)
}

func TestFindStops(t *testing.T) {
	tt := exampleTimetable(t)
	if s, err := tt.FindStops("s3"); err != nil || len(s) != 1 {
		t.Fatalf("stop_id lookup: %v %v", s, err)
	}
	if s, err := tt.FindStops("hospital"); err != nil || len(s) != 1 {
		t.Fatalf("case-insensitive name lookup: %v %v", s, err)
	}
	if _, err := tt.FindStops("Nowhere"); err == nil {
		t.Fatal("want error for unknown stop")
	}
	if _, err := tt.FindStops("e"); err == nil {
		t.Fatal("want ambiguity error for a substring matching several names")
	}
}

// randomFeed builds a feed with nStops stops and nTrips trips of 2..maxLen stops,
// all on one service that runs every day.
func randomFeed(rng *rand.Rand, nStops, nTrips, maxLen int) *gtfs.Feed {
	f := &gtfs.Feed{Routes: map[string]gtfs.Route{}, Services: map[string]*gtfs.Service{"all": gtfs.EveryDay()}}
	for i := 0; i < nStops; i++ {
		f.Stops = append(f.Stops, gtfs.Stop{ID: fmt.Sprint("s", i), Name: fmt.Sprint("stop ", i)})
	}
	span := maxLen - 1
	if span > nStops-1 {
		span = nStops - 1
	}
	for k := 0; k < nTrips; k++ {
		n := 2 + rng.Intn(span)
		t := gtfs.Trip{ID: fmt.Sprint("t", k), ServiceID: "all"}
		seen := map[int]bool{}
		now := int32(rng.Intn(20000))
		for i := 0; i < n; i++ {
			s := rng.Intn(nStops)
			for seen[s] {
				s = rng.Intn(nStops)
			}
			seen[s] = true
			if i > 0 {
				now += int32(60 + rng.Intn(600))
			}
			dep := now + int32(rng.Intn(3))*30
			t.Times = append(t.Times, gtfs.StopTime{
				Stop: int32(s), Arr: now, Dep: dep,
				CanBoard: rng.Intn(10) != 0, CanAlight: rng.Intn(10) != 0,
			})
			now = dep
		}
		f.Trips = append(f.Trips, t)
	}
	return f
}

// referenceEarliest is a slow fixpoint computation of the same question,
// written without the scan order, to check the planner against.
func referenceEarliest(f *gtfs.Feed, origin, dest, depart, buffer int32) int32 {
	ready := make([]int32, len(f.Stops))
	for i := range ready {
		ready[i] = inf
	}
	ready[origin] = depart
	best := inf
	for changed := true; changed; {
		changed = false
		for _, t := range f.Trips {
			boarded := false
			for _, st := range t.Times {
				if !boarded {
					if st.CanBoard && ready[st.Stop] <= st.Dep {
						boarded = true
					}
					continue
				}
				if !st.CanAlight {
					continue
				}
				if st.Stop == dest && st.Arr < best {
					best = st.Arr
				}
				if st.Arr+buffer < ready[st.Stop] {
					ready[st.Stop] = st.Arr + buffer
					changed = true
				}
			}
		}
	}
	return best
}

// checkJourney verifies that a journey uses real trips, in order, with the
// required change time, and that it starts and ends where it should.
func checkJourney(t *testing.T, f *gtfs.Feed, j *Journey, origin, dest, depart, buffer int32) {
	t.Helper()
	trips := map[string]gtfs.Trip{}
	for _, tr := range f.Trips {
		trips[tr.ID] = tr
	}
	name := func(s int32) string { return f.Stops[s].Name }
	if j.Legs[0].From != name(origin) || j.Legs[len(j.Legs)-1].To != name(dest) {
		t.Fatalf("journey does not start/end at the right stops: %+v", j.Legs)
	}
	if j.Departure < depart {
		t.Fatalf("departs %d before requested %d", j.Departure, depart)
	}
	for i, l := range j.Legs {
		tr, ok := trips[l.TripID]
		if !ok {
			t.Fatalf("unknown trip %s", l.TripID)
		}
		from, to := -1, -1
		for k, st := range tr.Times {
			if f.Stops[st.Stop].Name == l.From && st.Dep == l.Dep && from < 0 {
				from = k
			}
		}
		if from < 0 {
			t.Fatalf("leg %d: trip %s does not leave %s at %d", i, l.TripID, l.From, l.Dep)
		}
		for k := from + 1; k < len(tr.Times); k++ {
			if f.Stops[tr.Times[k].Stop].Name == l.To && tr.Times[k].Arr == l.Arr {
				to = k
				break
			}
		}
		if to < 0 {
			t.Fatalf("leg %d: trip %s does not reach %s at %d", i, l.TripID, l.To, l.Arr)
		}
		if !tr.Times[from].CanBoard || !tr.Times[to].CanAlight {
			t.Fatalf("leg %d boards or alights where that is not allowed", i)
		}
		if l.Stops != to-from {
			t.Fatalf("leg %d: Stops=%d, want %d", i, l.Stops, to-from)
		}
		if i > 0 {
			prev := j.Legs[i-1]
			if l.Dep < prev.Arr+buffer {
				t.Fatalf("change %d too short: arrive %d, leave %d, need %d", i, prev.Arr, l.Dep, buffer)
			}
		}
	}
}

func TestRandomNetworksMatchReference(t *testing.T) {
	rng := rand.New(rand.NewSource(1))
	journeys := 0
	for iter := 0; iter < 400; iter++ {
		nStops := 4 + rng.Intn(12)
		feed := randomFeed(rng, nStops, 5+rng.Intn(30), 6)
		tt := Build(feed)
		p := NewPlanner(tt)
		for q := 0; q < 10; q++ {
			origin := int32(rng.Intn(nStops))
			dest := int32(rng.Intn(nStops))
			if origin == dest {
				continue
			}
			depart := int32(rng.Intn(20000))
			buffer := int32(rng.Intn(4)) * 120
			want := referenceEarliest(feed, origin, dest, depart, buffer)
			j, err := p.Plan(Request{
				Origins: []int32{origin}, Destinations: []int32{dest},
				Date: wednesday, Depart: depart, MinTransfer: buffer,
			})
			if want == inf {
				if err == nil {
					t.Fatalf("iter %d: planner found %+v, reference found nothing", iter, j)
				}
				continue
			}
			if err != nil {
				t.Fatalf("iter %d: reference arrives %d, planner error: %v", iter, want, err)
			}
			if j.Arrival != want {
				t.Fatalf("iter %d: planner arrives %d, reference %d", iter, j.Arrival, want)
			}
			checkJourney(t, feed, j, origin, dest, depart, buffer)
			journeys++
		}
	}
	if journeys < 500 {
		t.Fatalf("too few journeys exercised: %d", journeys)
	}
}

func BenchmarkPlanLargeNetwork(b *testing.B) {
	rng := rand.New(rand.NewSource(7))
	feed := randomFeed(rng, 20000, 20000, 25)
	tt := Build(feed)
	p := NewPlanner(tt)
	req := Request{Origins: []int32{1}, Destinations: []int32{19999}, Date: wednesday, Depart: 8 * 3600, MinTransfer: 180}
	b.ReportMetric(float64(len(tt.Conns)), "connections")
	b.ResetTimer()
	for i := 0; i < b.N; i++ {
		_, _ = p.Plan(req)
	}
}
