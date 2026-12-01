package router

import (
	"errors"
	"fmt"
	"math/rand"
	"strings"
	"testing"

	"busplanner/gtfs"
)

const testDate = 20261201 // a Tuesday

var testDay = gtfs.DayFromDate(testDate)

func at(h, m int) int64 { return testDay*daySeconds + int64(h*3600+m*60) }

type tspec struct {
	stops    []int32
	arr, dep []int32
}

// mkFeed builds an in-memory feed with one service running only on testDate.
func mkFeed(nStops int, trips ...tspec) *gtfs.Feed {
	f := &gtfs.Feed{StopByID: map[string]int32{}}
	for i := 0; i < nStops; i++ {
		id := fmt.Sprintf("s%d", i)
		f.StopByID[id] = int32(i)
		f.Stops = append(f.Stops, gtfs.Stop{ID: id, Name: fmt.Sprintf("Stop %d", i)})
	}
	f.Routes = []gtfs.Route{{ID: "r", ShortName: "R"}}
	f.Services = []gtfs.Service{{ID: "all", Weekly: [7]bool{true, true, true, true, true, true, true},
		Start: testDate, End: testDate, Added: map[int32]bool{}, Removed: map[int32]bool{}}}
	for i, t := range trips {
		f.Trips = append(f.Trips, gtfs.Trip{ID: fmt.Sprintf("t%d", i), Route: 0, Service: 0,
			Stops: t.stops, Arr: t.arr, Dep: t.dep})
	}
	return f
}

func hm(h, m int) int32 { return int32(h*3600 + m*60) }

func mustPlan(t *testing.T, p *Planner, o, d int32, depart int64, opt Options) *Journey {
	t.Helper()
	j, err := p.Plan(o, d, depart, opt)
	if err != nil {
		t.Fatalf("Plan: unexpected error: %v", err)
	}
	return j
}

func expectNoJourney(t *testing.T, p *Planner, o, d int32, depart int64, opt Options) *NoJourneyError {
	t.Helper()
	j, err := p.Plan(o, d, depart, opt)
	var nj *NoJourneyError
	if !errors.As(err, &nj) {
		t.Fatalf("expected NoJourneyError, got journey=%+v err=%v", j, err)
	}
	return nj
}

func TestDirectRide(t *testing.T) {
	f := mkFeed(2, tspec{stops: []int32{0, 1}, dep: []int32{hm(8, 0), hm(8, 30)}, arr: []int32{hm(8, 0), hm(8, 30)}})
	p := New(f)
	j := mustPlan(t, p, 0, 1, at(7, 50), DefaultOptions)
	if j.Arrive != at(8, 30) || len(j.Legs) != 1 {
		t.Fatalf("got arrive %d legs %d", j.Arrive, len(j.Legs))
	}
}

func TestDepartureIsStrict(t *testing.T) {
	f := mkFeed(2, tspec{stops: []int32{0, 1}, dep: []int32{hm(8, 0), hm(8, 30)}, arr: []int32{hm(8, 0), hm(8, 30)}})
	p := New(f)
	expectNoJourney(t, p, 0, 1, at(8, 1), DefaultOptions)
	mustPlan(t, p, 0, 1, at(8, 0), DefaultOptions) // boarding at the exact departure time is fine
}

// Bus A: stop0 08:00 -> stop1 08:20. Bus B: stop1 08:22 -> stop2 08:40.
// The change at stop1 has a 2 minute gap.
func TestTransferNeedsMinChange(t *testing.T) {
	f := mkFeed(3,
		tspec{stops: []int32{0, 1}, dep: []int32{hm(8, 0), hm(8, 20)}, arr: []int32{hm(8, 0), hm(8, 20)}},
		tspec{stops: []int32{1, 2}, dep: []int32{hm(8, 22), hm(8, 40)}, arr: []int32{hm(8, 22), hm(8, 40)}},
	)
	p := New(f)
	nj := expectNoJourney(t, p, 0, 2, at(7, 55), Options{MinChange: 180, MaxTravel: daySeconds})
	if !strings.Contains(nj.Reason, "at least 3 minutes") {
		t.Errorf("reason should mention the change time, got: %s", nj.Reason)
	}
	j := mustPlan(t, p, 0, 2, at(7, 55), Options{MinChange: 120, MaxTravel: daySeconds})
	if j.Arrive != at(8, 40) || len(j.Legs) != 2 || j.Legs[1].From != 1 {
		t.Fatalf("with 2 min change: arrive %d legs %+v", j.Arrive, j.Legs)
	}
}

func TestStayOnBusIsNotAChange(t *testing.T) {
	f := mkFeed(3, tspec{stops: []int32{0, 1, 2}, dep: []int32{hm(8, 0), hm(8, 10), hm(8, 20)}, arr: []int32{hm(8, 0), hm(8, 10), hm(8, 20)}})
	j := mustPlan(t, New(f), 0, 2, at(7, 0), DefaultOptions)
	if len(j.Legs) != 1 || j.Arrive != at(8, 20) {
		t.Fatalf("expected one leg arriving 08:20, got %+v", j)
	}
}

// The earliest journey can use a longer ride with fewer changes if it is
// earlier: A->C directly on a slow bus beats two quick buses that wait.
func TestEarliestArrivalNotFewestChanges(t *testing.T) {
	f := mkFeed(4,
		tspec{stops: []int32{0, 1}, dep: []int32{hm(8, 0), hm(8, 10)}, arr: []int32{hm(8, 0), hm(8, 10)}},
		tspec{stops: []int32{1, 3}, dep: []int32{hm(8, 20), hm(9, 0)}, arr: []int32{hm(8, 20), hm(9, 0)}},
		tspec{stops: []int32{0, 2, 3}, dep: []int32{hm(8, 5), hm(8, 30), hm(8, 40)}, arr: []int32{hm(8, 5), hm(8, 30), hm(8, 40)}},
	)
	j := mustPlan(t, New(f), 0, 3, at(7, 59), Options{MinChange: 0, MaxTravel: daySeconds})
	if j.Arrive != at(8, 40) {
		t.Fatalf("expected earliest arrival 08:40 on the direct bus, got %s", FormatTime(j.Arrive, testDay))
	}
}

func TestMidnightCrossing(t *testing.T) {
	// Departs 24:30 on the service day, i.e. 00:30 the next morning.
	f := mkFeed(2, tspec{stops: []int32{0, 1}, dep: []int32{hm(24, 30), hm(24, 50)}, arr: []int32{hm(24, 30), hm(24, 50)}})
	j := mustPlan(t, New(f), 0, 1, at(23, 50), DefaultOptions)
	if j.Arrive != testDay*daySeconds+int64(hm(24, 50)) {
		t.Fatalf("arrive %d", j.Arrive)
	}
	if got := FormatTime(j.Arrive, testDay); got != "00:50 (+1)" {
		t.Fatalf("FormatTime = %q", got)
	}
}

func TestNoServiceOnDate(t *testing.T) {
	f := mkFeed(2, tspec{stops: []int32{0, 1}, dep: []int32{hm(8, 0), hm(8, 30)}, arr: []int32{hm(8, 0), hm(8, 30)}})
	p := New(f)
	nj := expectNoJourney(t, p, 0, 1, testDay*daySeconds+int64(hm(7, 0))+daySeconds, DefaultOptions)
	if !strings.Contains(nj.Reason, "no bus leaves") {
		t.Errorf("reason: %s", nj.Reason)
	}
}

func TestUnreachableDestination(t *testing.T) {
	f := mkFeed(3, tspec{stops: []int32{0, 1}, dep: []int32{hm(8, 0), hm(8, 30)}, arr: []int32{hm(8, 0), hm(8, 30)}})
	nj := expectNoJourney(t, New(f), 0, 2, at(7, 0), DefaultOptions)
	if !strings.Contains(nj.Reason, "no bus reaches") {
		t.Errorf("reason: %s", nj.Reason)
	}
}

func TestNoBusAfterTime(t *testing.T) {
	f := mkFeed(2, tspec{stops: []int32{0, 1}, dep: []int32{hm(8, 0), hm(8, 30)}, arr: []int32{hm(8, 0), hm(8, 30)}})
	expectNoJourney(t, New(f), 0, 1, at(9, 0), DefaultOptions)
}

func TestMaxTravelLimitsSearch(t *testing.T) {
	f := mkFeed(2, tspec{stops: []int32{0, 1}, dep: []int32{hm(20, 0), hm(20, 30)}, arr: []int32{hm(20, 0), hm(20, 30)}})
	expectNoJourney(t, New(f), 0, 1, at(8, 0), Options{MinChange: 180, MaxTravel: 3600})
	mustPlan(t, New(f), 0, 1, at(8, 0), Options{MinChange: 180, MaxTravel: 13 * 3600})
}

func TestSameStopIsAnError(t *testing.T) {
	f := mkFeed(2, tspec{stops: []int32{0, 1}, dep: []int32{hm(8, 0), hm(8, 30)}, arr: []int32{hm(8, 0), hm(8, 30)}})
	if _, err := New(f).Plan(0, 0, at(8, 0), DefaultOptions); err == nil {
		t.Fatal("expected error for same origin and destination")
	}
}

// bruteForce enumerates every ride sequence (no trip twice) and returns the
// earliest arrival at dest. It is exponential, so it is only for tiny feeds.
func bruteForce(f *gtfs.Feed, o, d int32, depart, minChange int64) (int64, bool) {
	best := int64(unset)
	used := make([]bool, len(f.Trips))
	var rec func(stop int32, t int64, last int)
	rec = func(stop int32, t int64, last int) {
		if stop == d {
			if t < best {
				best = t
			}
			return
		}
		if t >= best {
			return
		}
		buf := minChange
		if last < 0 {
			buf = 0
		}
		for ti := range f.Trips {
			if used[ti] {
				continue
			}
			tr := &f.Trips[ti]
			for i := range tr.Stops {
				if tr.Stops[i] != stop {
					continue
				}
				if testDay*daySeconds+int64(tr.Dep[i]) < t+buf {
					continue
				}
				used[ti] = true
				for j := i + 1; j < len(tr.Stops); j++ {
					rec(tr.Stops[j], testDay*daySeconds+int64(tr.Arr[j]), ti)
				}
				used[ti] = false
			}
		}
	}
	rec(o, depart, -1)
	return best, best != unset
}

func TestAgainstBruteForce(t *testing.T) {
	rng := rand.New(rand.NewSource(1))
	checked, found := 0, 0
	for iter := 0; iter < 400; iter++ {
		nStops := 2 + rng.Intn(4)
		var trips []tspec
		for k := 0; k < 1+rng.Intn(5); k++ {
			n := 2 + rng.Intn(3)
			var sp tspec
			cur := int32(rng.Intn(nStops))
			tm := int32(rng.Intn(3 * 3600))
			for i := 0; i < n; i++ {
				if i > 0 {
					next := int32(rng.Intn(nStops))
					for next == cur {
						next = int32(rng.Intn(nStops))
					}
					cur = next
				}
				sp.stops = append(sp.stops, cur)
				if i == 0 {
					sp.arr = append(sp.arr, tm)
					sp.dep = append(sp.dep, tm)
				} else {
					tm += int32(60 + rng.Intn(1200))
					sp.arr = append(sp.arr, tm)
					tm += int32(rng.Intn(120))
					sp.dep = append(sp.dep, tm)
				}
			}
			trips = append(trips, sp)
		}
		f := mkFeed(nStops, trips...)
		p := New(f)
		for q := 0; q < 5; q++ {
			o := int32(rng.Intn(nStops))
			d := int32(rng.Intn(nStops))
			if o == d {
				continue
			}
			depart := at(0, 0) + int64(rng.Intn(3*3600))
			minChange := int64([]int{0, 60, 120, 300}[rng.Intn(4)])
			opt := Options{MinChange: minChange, MaxTravel: daySeconds}

			want, ok := bruteForce(f, o, d, depart, minChange)
			j, err := p.Plan(o, d, depart, opt)
			checked++
			if !ok {
				if err == nil {
					t.Fatalf("iter %d: planner found journey arriving %d, brute force found none", iter, j.Arrive)
				}
				continue
			}
			found++
			if err != nil {
				t.Fatalf("iter %d: brute force arrives %d, planner error %v", iter, want, err)
			}
			if j.Arrive != want {
				t.Fatalf("iter %d: planner arrives %d, brute force %d", iter, j.Arrive, want)
			}
			checkLegs(t, f, j, minChange, o, d)
		}
	}
	if found < 100 {
		t.Fatalf("too few reachable queries to be meaningful: %d of %d", found, checked)
	}
	t.Logf("checked %d queries, %d reachable, all match brute force", checked, found)
}

// checkLegs verifies that a journey is physically consistent.
func checkLegs(t *testing.T, f *gtfs.Feed, j *Journey, minChange int64, o, d int32) {
	t.Helper()
	if len(j.Legs) == 0 {
		t.Fatal("journey without legs")
	}
	if j.Legs[0].From != o || j.Legs[len(j.Legs)-1].To != d {
		t.Fatalf("journey does not start at origin / end at destination: %+v", j.Legs)
	}
	var prevArr int64 = j.Depart
	usedTrips := map[int32]bool{}
	for k, l := range j.Legs {
		if usedTrips[l.Trip] {
			t.Fatalf("trip %d used twice", l.Trip)
		}
		usedTrips[l.Trip] = true
		if k > 0 {
			if l.Dep < prevArr+minChange {
				t.Fatalf("leg %d boards %d, previous arrival %d, min change %d", k, l.Dep, prevArr, minChange)
			}
			if j.Legs[k-1].To != l.From {
				t.Fatalf("leg %d does not continue from previous leg's stop", k)
			}
		}
		tr := &f.Trips[l.Trip]
		okDep, okArr := false, false
		for i := range tr.Stops {
			if tr.Stops[i] == l.From && testDay*daySeconds+int64(tr.Dep[i]) == l.Dep {
				okDep = true
				for jx := i + 1; jx < len(tr.Stops); jx++ {
					if tr.Stops[jx] == l.To && testDay*daySeconds+int64(tr.Arr[jx]) == l.Arr {
						okArr = true
					}
				}
			}
		}
		if !okDep || !okArr {
			t.Fatalf("leg %d does not match its trip timetable: %+v", k, l)
		}
		prevArr = l.Arr
	}
	if prevArr != j.Arrive {
		t.Fatalf("arrive %d but last leg arrives %d", j.Arrive, prevArr)
	}
}

// Loads the sample city feed and checks answers that are easy to verify by hand.
func TestCityFeed(t *testing.T) {
	f, err := gtfs.Load("../testdata/city")
	if err != nil {
		t.Fatal(err)
	}
	p := New(f)
	find := func(name string) int32 {
		i, err := f.FindStop(name)
		if err != nil {
			t.Fatal(err)
		}
		return i
	}
	tue := gtfs.DayFromDate(20261201)
	sat := gtfs.DayFromDate(20261205)
	xmas := gtfs.DayFromDate(20261225)
	at2 := func(day int64, h, m int) int64 { return day*daySeconds + int64(h*3600+m*60) }

	// T1 08:00 -> 08:20 University. Missed at 08:05; T2 at 08:30 gets there 08:50.
	j := mustPlan(t, p, find("Central Station"), find("University"), at2(tue, 8, 5), DefaultOptions)
	if j.Arrive != at2(tue, 8, 50) || len(j.Legs) != 1 {
		t.Fatalf("08:05 Central->University: arrive %s legs %d", FormatTime(j.Arrive, tue), len(j.Legs))
	}
	j = mustPlan(t, p, find("Central Station"), find("University"), at2(tue, 7, 50), DefaultOptions)
	if j.Arrive != at2(tue, 8, 20) {
		t.Fatalf("07:50 Central->University: arrive %s", FormatTime(j.Arrive, tue))
	}

	// Harbour -> University needs a change at Market Square: T3 arrives 08:35,
	// T2 leaves Market Square at an interpolated 08:40.
	j = mustPlan(t, p, find("Harbour"), find("University"), at2(tue, 8, 0), DefaultOptions)
	if j.Arrive != at2(tue, 8, 50) || len(j.Legs) != 2 {
		t.Fatalf("Harbour->University: arrive %s legs %d", FormatTime(j.Arrive, tue), len(j.Legs))
	}
	checkLegs(t, f, j, 180, find("Harbour"), find("University"))
	// With a 10 minute change time the 5 minute connection is not allowed.
	expectNoJourney(t, p, find("Harbour"), find("University"), at2(tue, 8, 0), Options{MinChange: 600, MaxTravel: daySeconds})

	// Saturday: T4 runs 25:10 -> 25:40, i.e. 01:10 -> 01:40 on Sunday. From
	// Saturday 00:30 that is 25h10m away, so only a window over that finds it.
	j = mustPlan(t, p, find("Harbour"), find("Airport"), at2(sat, 0, 30), Options{MinChange: 180, MaxTravel: 26 * 3600})
	if got := FormatTime(j.Arrive, sat); got != "01:40 (+1)" {
		t.Fatalf("Saturday Harbour->Airport arrive %s", got)
	}
	expectNoJourney(t, p, find("Harbour"), find("Airport"), at2(sat, 0, 30), DefaultOptions)
	expectNoJourney(t, p, find("Harbour"), find("Airport"), at2(sat, 0, 30), Options{MinChange: 180, MaxTravel: 3 * 3600})
	// No weekday service on Saturday for R1 lines, and no weekend service on Tuesday.
	expectNoJourney(t, p, find("Harbour"), find("Airport"), at2(tue, 0, 30), DefaultOptions)

	// Christmas Day removes the weekday service.
	nj := expectNoJourney(t, p, find("Central Station"), find("University"), at2(xmas, 7, 0), DefaultOptions)
	if !strings.Contains(nj.Reason, "no bus leaves Central Station") {
		t.Errorf("Christmas reason: %s", nj.Reason)
	}

	// Ambiguous and unknown names are reported, not guessed.
	if _, err := f.FindStop("a"); err == nil || !strings.Contains(err.Error(), "ambiguous") {
		t.Errorf("expected ambiguity error, got %v", err)
	}
	if _, err := f.FindStop("Nowhere"); err == nil {
		t.Error("expected not-found error")
	}
}

// Large synthetic network: about 20k stops, 30k trips of 25 stops each.
func largeFeed(nStops, nTrips, stopsPerTrip int, seed int64) *gtfs.Feed {
	rng := rand.New(rand.NewSource(seed))
	f := &gtfs.Feed{StopByID: map[string]int32{}}
	for i := 0; i < nStops; i++ {
		f.Stops = append(f.Stops, gtfs.Stop{ID: fmt.Sprint("s", i), Name: fmt.Sprint("Stop ", i)})
	}
	f.Routes = []gtfs.Route{{ID: "r", ShortName: "R"}}
	f.Services = []gtfs.Service{{ID: "all", Weekly: [7]bool{true, true, true, true, true, true, true}, Added: map[int32]bool{}, Removed: map[int32]bool{}}}
	for k := 0; k < nTrips; k++ {
		var tr gtfs.Trip
		tr.ID = fmt.Sprint("t", k)
		tr.Service = 0
		cur := rng.Intn(nStops)
		tm := int32(5*3600 + rng.Intn(17*3600))
		for i := 0; i < stopsPerTrip; i++ {
			if i > 0 {
				cur = (cur + 1 + rng.Intn(400)) % nStops
				tm += int32(60 + rng.Intn(120))
			}
			tr.Stops = append(tr.Stops, int32(cur))
			tr.Arr = append(tr.Arr, tm)
			tm += 20
			tr.Dep = append(tr.Dep, tm)
		}
		f.Trips = append(f.Trips, tr)
	}
	return f
}

func BenchmarkPlanLarge(b *testing.B) {
	f := largeFeed(20000, 30000, 25, 7)
	p := New(f)
	day := gtfs.DayFromDate(20261201)
	rng := rand.New(rand.NewSource(3))
	// Warm the day cache once so the benchmark measures queries only.
	if _, err := p.Plan(0, 1, day*daySeconds+8*3600, DefaultOptions); err != nil {
		var nj *NoJourneyError
		if !errors.As(err, &nj) {
			b.Fatal(err)
		}
	}
	b.ResetTimer()
	found := 0
	for i := 0; i < b.N; i++ {
		o := int32(rng.Intn(len(f.Stops)))
		d := int32(rng.Intn(len(f.Stops)))
		if o == d {
			d = (d + 1) % int32(len(f.Stops))
		}
		if _, err := p.Plan(o, d, day*daySeconds+int64(8*3600+rng.Intn(3600)), DefaultOptions); err == nil {
			found++
		}
	}
	b.ReportMetric(float64(found)/float64(b.N), "reachable/op")
}
