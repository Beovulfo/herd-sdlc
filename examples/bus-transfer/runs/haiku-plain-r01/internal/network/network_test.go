package network

import (
	"fmt"
	"math/rand"
	"strings"
	"testing"
	"time"
)

var testDate = time.Date(2026, 11, 30, 0, 0, 0, 0, time.UTC)

var everyDay = [7]bool{true, true, true, true, true, true, true}

// hm builds seconds since midnight from clock values, for readable fixtures.
func hm(h, m int) int32 { return int32(h*3600 + m*60) }

// fixture builds a small hand-made network and returns it with stop indices.
type fixture struct {
	b     *Builder
	stops map[string]int32
}

func newFixture(names ...string) *fixture {
	f := &fixture{b: NewBuilder(), stops: map[string]int32{}}
	for _, n := range names {
		i, err := f.b.AddStop(n, n, 52, 4)
		if err != nil {
			panic(err)
		}
		f.stops[n] = i
	}
	return f
}

// trip adds a trip through the named stops; times is one (arr, dep) pair per stop.
func (f *fixture) trip(t *testing.T, id, svc string, names []string, times [][2]int32) {
	t.Helper()
	var st []StopTime
	for i, n := range names {
		st = append(st, StopTime{Stop: f.stops[n], Arr: times[i][0], Dep: times[i][1]})
	}
	if err := f.b.AddTrip(id, "R-"+id, svc, st); err != nil {
		t.Fatal(err)
	}
}

func query(from, to []int32, depart int32, margin int32) Query {
	return Query{From: from, To: to, Date: testDate, Depart: depart, MinChange: margin}
}

// Tests whose fixtures use the "all days" service.
func allDaysFixture(f *fixture) {
	f.b.SetService(Service{ID: "all", Weekdays: everyDay, From: 20000101, To: 20991231})
}

func TestDirectRide(t *testing.T) {
	f := newFixture("A", "B", "C")
	allDaysFixture(f)
	f.trip(t, "bus1", "all", []string{"A", "B", "C"},
		[][2]int32{{hm(8, 0), hm(8, 0)}, {hm(8, 10), hm(8, 11)}, {hm(8, 25), hm(8, 25)}})
	n := f.b.Build()

	res := n.Plan(query([]int32{f.stops["A"]}, []int32{f.stops["C"]}, hm(7, 50), 180))
	if res.Journey == nil {
		t.Fatalf("expected a journey, got: %s", res.Reason)
	}
	if res.Journey.Arrive != hm(8, 25) || len(res.Journey.Legs) != 1 {
		t.Fatalf("got arrive %s legs %d", Clock(res.Journey.Arrive), len(res.Journey.Legs))
	}
	if res.Journey.Legs[0].TripID != "bus1" || res.Journey.Legs[0].Kind != Ride {
		t.Fatalf("unexpected leg %+v", res.Journey.Legs[0])
	}
}

func TestTransferNeedsMinimumChangeTime(t *testing.T) {
	// bus1 reaches B at 08:10, bus2 leaves B at 08:12: a 2-minute change.
	build := func() *Network {
		f := newFixture("A", "B", "C")
		allDaysFixture(f)
		f.trip(t, "bus1", "all", []string{"A", "B"},
			[][2]int32{{hm(8, 0), hm(8, 0)}, {hm(8, 10), hm(8, 10)}})
		f.trip(t, "bus2", "all", []string{"B", "C"},
			[][2]int32{{hm(8, 12), hm(8, 12)}, {hm(8, 30), hm(8, 30)}})
		return f.b.Build()
	}
	n := build()
	a := mustStop(t, n, "A")
	c := mustStop(t, n, "C")

	if res := n.Plan(query(a, c, hm(7, 55), 180)); res.Journey != nil {
		t.Fatalf("2-minute change must be refused with a 3-minute buffer, got arrival %s", Clock(res.Journey.Arrive))
	} else if !strings.Contains(res.Reason, "no bus can be caught") && !strings.Contains(res.Reason, "in time") {
		t.Fatalf("unexpected reason: %s", res.Reason)
	}

	res := n.Plan(query(a, c, hm(7, 55), 60))
	if res.Journey == nil || res.Journey.Arrive != hm(8, 30) || len(res.Journey.Legs) != 2 {
		t.Fatalf("with a 1-minute buffer the 2-leg journey should work, got %+v", res)
	}
}

func mustStop(t *testing.T, n *Network, id string) []int32 {
	t.Helper()
	ids := n.FindStops(id)
	if len(ids) != 1 {
		t.Fatalf("stop %q: found %d", id, len(ids))
	}
	return ids
}

func TestWaitAtStopStaysOnSameStopTransfer(t *testing.T) {
	f := newFixture("A", "B", "C")
	allDaysFixture(f)
	f.trip(t, "bus1", "all", []string{"A", "B"},
		[][2]int32{{hm(8, 0), hm(8, 0)}, {hm(8, 10), hm(8, 10)}})
	f.trip(t, "bus2", "all", []string{"B", "C"},
		[][2]int32{{hm(8, 13), hm(8, 13)}, {hm(8, 30), hm(8, 30)}})
	n := f.b.Build()
	res := n.Plan(query(mustStop(t, n, "A"), mustStop(t, n, "C"), hm(7, 55), 180))
	if res.Journey == nil || res.Journey.Arrive != hm(8, 30) {
		t.Fatalf("expected arrival 08:30, got %+v", res)
	}
	if len(res.Journey.Legs) != 2 || res.Journey.Legs[1].Dep != hm(8, 13) {
		t.Fatalf("expected a change at B onto the 08:13 bus, got %+v", res.Journey.Legs)
	}
}

func TestWalkingBetweenNearbyStops(t *testing.T) {
	f := newFixture("A", "B", "B2", "C")
	allDaysFixture(f)
	f.b.SetMaxWalk(300)
	f.b.AddFootpath(f.stops["B"], f.stops["B2"], 120)
	f.trip(t, "bus1", "all", []string{"A", "B"},
		[][2]int32{{hm(8, 0), hm(8, 0)}, {hm(8, 10), hm(8, 10)}})
	f.trip(t, "bus2", "all", []string{"B2", "C"},
		[][2]int32{{hm(8, 20), hm(8, 20)}, {hm(8, 40), hm(8, 40)}})
	n := f.b.Build()
	// Walk takes 2 min, then 3 min of change time: bus2 at 08:20 is the first
	// that can be caught (08:10 + 2 + 3 = 08:15 <= 08:20).
	res := n.Plan(query(mustStop(t, n, "A"), mustStop(t, n, "C"), hm(7, 55), 180))
	if res.Journey == nil || res.Journey.Arrive != hm(8, 40) {
		t.Fatalf("expected arrival 08:40 via a walk, got %+v", res)
	}
	if len(res.Journey.Legs) != 3 || res.Journey.Legs[1].Kind != Walk {
		t.Fatalf("expected ride, walk, ride; got %+v", res.Journey.Legs)
	}
}

func TestWalkOnlyAndSameStop(t *testing.T) {
	f := newFixture("A", "B")
	allDaysFixture(f)
	f.b.SetMaxWalk(300)
	f.b.AddFootpath(f.stops["A"], f.stops["B"], 90)
	n := f.b.Build()

	res := n.Plan(query(mustStop(t, n, "A"), mustStop(t, n, "B"), hm(9, 0), 180))
	if res.Journey == nil || res.Journey.Arrive != hm(9, 0)+90 || res.Journey.Legs[0].Kind != Walk {
		t.Fatalf("expected a 90 s walk, got %+v", res)
	}
	res = n.Plan(query(mustStop(t, n, "A"), mustStop(t, n, "A"), hm(9, 0), 180))
	if res.Journey == nil || len(res.Journey.Legs) != 0 || res.Journey.Arrive != hm(9, 0) {
		t.Fatalf("same stop should be an empty journey, got %+v", res)
	}
}

func TestNotPossibleReasons(t *testing.T) {
	f := newFixture("A", "B", "X", "Y")
	f.b.SetService(Service{ID: "all", Weekdays: everyDay, From: 20000101, To: 20991231})
	f.b.SetService(Service{ID: "off", Weekdays: everyDay, From: 20000101, To: 20991231,
		Removed: map[int]bool{20261130: true}})
	f.trip(t, "bus1", "all", []string{"A", "B"},
		[][2]int32{{hm(8, 0), hm(8, 0)}, {hm(8, 10), hm(8, 10)}})
	f.trip(t, "off1", "off", []string{"X", "Y"},
		[][2]int32{{hm(8, 0), hm(8, 0)}, {hm(8, 10), hm(8, 10)}})
	n := f.b.Build()

	cases := []struct {
		name     string
		from, to string
		depart   int32
		want     string
	}{
		{"too late", "A", "B", hm(8, 5), "no bus can be caught"},
		{"not connected", "A", "X", hm(7, 0), "no bus route connects"},
		{"no service that day", "X", "Y", hm(7, 0), "no bus serves"},
	}
	for _, c := range cases {
		res := n.Plan(query(mustStop(t, n, c.from), mustStop(t, n, c.to), c.depart, 180))
		if res.Journey != nil {
			t.Errorf("%s: expected no journey, got arrival %s", c.name, Clock(res.Journey.Arrive))
			continue
		}
		if !strings.Contains(res.Reason, c.want) {
			t.Errorf("%s: reason %q does not contain %q", c.name, res.Reason, c.want)
		}
	}
}

func TestAfterMidnightAndPreviousServiceDay(t *testing.T) {
	f := newFixture("A", "B")
	// Runs on the service day before the query date only, at 25:00 (01:00 on
	// the query date). It must be found with a departure of 01:00 that day.
	f.b.SetService(Service{ID: "yest", Added: map[int]bool{20261129: true}})
	f.trip(t, "night", "yest", []string{"A", "B"},
		[][2]int32{{25 * 3600, 25 * 3600}, {25*3600 + 900, 25*3600 + 900}})
	// Also a trip on the query date with times past midnight (24:30).
	f.b.SetService(Service{ID: "all", Weekdays: everyDay, From: 20000101, To: 20991231})
	f.trip(t, "late", "all", []string{"B", "A"},
		[][2]int32{{24*3600 + 1800, 24*3600 + 1800}, {24*3600 + 2400, 24*3600 + 2400}})
	n := f.b.Build()

	res := n.Plan(query(mustStop(t, n, "A"), mustStop(t, n, "B"), 0, 180))
	if res.Journey == nil || res.Journey.Depart != hm(1, 0) || res.Journey.Arrive != hm(1, 15) {
		t.Fatalf("expected the 01:00 night bus, got %+v", res)
	}
	res = n.Plan(query(mustStop(t, n, "B"), mustStop(t, n, "A"), hm(23, 0), 180))
	if res.Journey == nil || res.Journey.Depart != 24*3600+1800 || res.Journey.Arrive != 24*3600+2400 {
		t.Fatalf("expected the 24:30 bus, got %+v", res)
	}
}

func TestEmptyQueryAndConnectionCount(t *testing.T) {
	f := newFixture("A", "B")
	allDaysFixture(f)
	f.trip(t, "bus", "all", []string{"A", "B"},
		[][2]int32{{hm(8, 0), hm(8, 0)}, {hm(8, 10), hm(8, 10)}})
	n := f.b.Build()
	// Empty query: no origin.
	if res := n.Plan(Query{Date: testDate, Depart: 0, MinChange: 180}); res.Journey != nil {
		t.Fatal("no stops should give no journey")
	}
	if n.NumConnections() != 1 {
		t.Fatalf("want 1 connection, got %d", n.NumConnections())
	}
}

// ---- Randomised check against a brute-force reference --------------------

// refInstances expands trips into the concrete runs that operate around the
// query date, using the same day-shift convention as the search.
func refInstances(n *Network, date time.Time) [][]StopTime {
	var out [][]StopTime
	for _, day := range []int{0, -1} {
		d := date.AddDate(0, 0, day)
		shift := int32(day * DaySecs)
		for ti := range n.Trips {
			t := &n.Trips[ti]
			if !n.Services[t.Service].RunsOn(d) {
				continue
			}
			st := make([]StopTime, len(t.Stops))
			for i, s := range t.Stops {
				st[i] = StopTime{Stop: s.Stop, Arr: s.Arr + shift, Dep: s.Dep + shift}
			}
			out = append(out, st)
		}
	}
	return out
}

// refEarliest finds the earliest arrival by iterating to a fixed point over
// trip runs, with no connection scan. It shares only the rules with the search.
func refEarliest(n *Network, q Query) int32 {
	ns := len(n.Stops)
	isTo := make([]bool, ns)
	for _, t := range q.To {
		isTo[t] = true
	}
	ready := make([]int32, ns)
	for i := range ready {
		ready[i] = inf
	}
	best := int32(inf)
	for _, f := range q.From {
		ready[f] = min(ready[f], q.Depart)
		if isTo[f] {
			best = min(best, q.Depart)
		}
		to, secs := n.Walk(f)
		for k, u := range to {
			ready[u] = min(ready[u], q.Depart+secs[k])
			if isTo[u] {
				best = min(best, q.Depart+secs[k])
			}
		}
	}
	runs := refInstances(n, q.Date)
	for changed := true; changed; {
		changed = false
		for _, st := range runs {
			first := -1
			for i := 0; i+1 < len(st); i++ {
				if ready[st[i].Stop] <= st[i].Dep {
					first = i
					break
				}
			}
			if first < 0 {
				continue
			}
			for j := first + 1; j < len(st); j++ {
				a, s := st[j].Arr, st[j].Stop
				if isTo[s] {
					best = min(best, a)
				}
				if a+q.MinChange < ready[s] {
					ready[s] = a + q.MinChange
					changed = true
				}
				to, secs := n.Walk(s)
				for k, u := range to {
					c := a + secs[k]
					if isTo[u] {
						best = min(best, c)
					}
					if c+q.MinChange < ready[u] {
						ready[u] = c + q.MinChange
						changed = true
					}
				}
			}
		}
	}
	return best
}

// randomNetwork builds a random timetable with several services, walking links
// and trips that cross midnight.
func randomNetwork(r *rand.Rand) *Network {
	b := NewBuilder()
	ns := 3 + r.Intn(25)
	for i := 0; i < ns; i++ {
		lat := 52 + r.Float64()*0.02
		lon := 4 + r.Float64()*0.03
		if _, err := b.AddStop(fmt.Sprintf("s%d", i), fmt.Sprintf("S%d", i), lat, lon); err != nil {
			panic(err)
		}
	}
	b.SetMaxWalk(int32(200 + r.Intn(300)))
	b.AddGeoFootpaths(float64(100+r.Intn(400)), 1.2)
	b.SetService(Service{ID: "all", Weekdays: everyDay, From: 20000101, To: 20991231})
	b.SetService(Service{ID: "removed", Weekdays: everyDay, From: 20000101, To: 20991231,
		Removed: map[int]bool{20261130: true}})
	b.SetService(Service{ID: "yest", Added: map[int]bool{20261129: true}})

	nt := 1 + r.Intn(40)
	svcs := []string{"all", "removed", "yest"}
	for k := 0; k < nt; k++ {
		n := 2 + r.Intn(6)
		if n > ns {
			n = ns
		}
		perm := r.Perm(ns)[:n]
		cur := int32(r.Intn(DaySecs + 20000))
		var st []StopTime
		for j, s := range perm {
			if j > 0 {
				cur += int32(30 + r.Intn(900))
			}
			arr := cur
			cur += int32(r.Intn(60))
			st = append(st, StopTime{Stop: int32(s), Arr: arr, Dep: cur})
		}
		if err := b.AddTrip(fmt.Sprintf("t%d", k), fmt.Sprintf("r%d", k%5), svcs[r.Intn(len(svcs))], st); err != nil {
			panic(err)
		}
	}
	return b.Build()
}

func TestMatchesReferenceOnRandomNetworks(t *testing.T) {
	r := rand.New(rand.NewSource(1))
	checked, found := 0, 0
	for iter := 0; iter < 400; iter++ {
		n := randomNetwork(r)
		for qi := 0; qi < 25; qi++ {
			q := Query{
				From:      []int32{int32(r.Intn(len(n.Stops)))},
				To:        []int32{int32(r.Intn(len(n.Stops)))},
				Date:      testDate,
				Depart:    int32(r.Intn(DaySecs + 10000)),
				MinChange: int32([]int{1, 60, 180, 600}[r.Intn(4)]),
			}
			if r.Intn(2) == 0 {
				q.From = append(q.From, int32(r.Intn(len(n.Stops))))
			}
			if r.Intn(3) == 0 {
				q.To = append(q.To, int32(r.Intn(len(n.Stops))))
			}
			want := refEarliest(n, q)
			res := n.Plan(q)
			checked++
			if want == inf {
				if res.Journey != nil {
					t.Fatalf("iter %d q %d: reference says unreachable, search arrived %s", iter, qi, Clock(res.Journey.Arrive))
				}
				continue
			}
			found++
			if res.Journey == nil {
				t.Fatalf("iter %d q %d: reference arrives %s, search says: %s", iter, qi, Clock(want), res.Reason)
			}
			if res.Journey.Arrive != want {
				t.Fatalf("iter %d q %d: arrival %s, reference %s", iter, qi, Clock(res.Journey.Arrive), Clock(want))
			}
			checkJourney(t, n, q, res.Journey)
		}
	}
	t.Logf("checked %d queries, %d with a journey", checked, found)
	if found < 500 {
		t.Fatalf("random test too weak: only %d reachable queries", found)
	}
}

// checkJourney verifies that the itinerary is physically consistent: legs
// chain together, rides exist in the timetable, and every change respects the
// minimum change time.
func checkJourney(t *testing.T, n *Network, q Query, j *Journey) {
	t.Helper()
	if len(j.Legs) == 0 {
		// Zero-length journeys are only valid when an origin is a destination.
		if j.Arrive != q.Depart {
			t.Fatalf("empty journey arrives %d, departs %d", j.Arrive, q.Depart)
		}
		for _, f := range q.From {
			if contains(q.To, f) {
				return
			}
		}
		t.Fatal("empty journey without a stop common to origin and destination")
	}
	first, last := j.Legs[0], j.Legs[len(j.Legs)-1]
	if !contains(q.From, first.From) || first.Dep < q.Depart || j.Depart != first.Dep {
		t.Fatalf("bad start: %+v (query %+v)", first, q)
	}
	if !contains(q.To, last.To) || last.Arr != j.Arrive {
		t.Fatalf("bad end: %+v, journey arrive %d", last, j.Arrive)
	}
	for i, l := range j.Legs {
		if l.Arr < l.Dep {
			t.Fatalf("leg %d goes backwards: %+v", i, l)
		}
		switch l.Kind {
		case Walk:
			to, secs := n.Walk(l.From)
			ok := false
			for k := range to {
				if to[k] == l.To && secs[k] == l.Arr-l.Dep {
					ok = true
				}
			}
			if !ok {
				t.Fatalf("leg %d: walk %d->%d of %ds is not a known footpath", i, l.From, l.To, l.Arr-l.Dep)
			}
		case Ride:
			if !rideExists(n, l) {
				t.Fatalf("leg %d: ride %+v is not in the timetable", i, l)
			}
		}
		if i == 0 {
			continue
		}
		prev := j.Legs[i-1]
		if l.From != prev.To {
			t.Fatalf("leg %d does not start where leg %d ended: %+v then %+v", i, i-1, prev, l)
		}
		if l.Kind == Ride && prev.Kind == Ride && l.Dep-prev.Arr < q.MinChange {
			t.Fatalf("change at stop %d gives %ds, need %ds", l.From, l.Dep-prev.Arr, q.MinChange)
		}
		// A walk that opens the journey is not a change of vehicle, so it needs
		// no buffer; a walk after a bus is a change and does.
		if l.Kind == Ride && prev.Kind == Walk && i-1 > 0 && l.Dep-prev.Arr < q.MinChange {
			t.Fatalf("walk then bus gives %ds, need %ds", l.Dep-prev.Arr, q.MinChange)
		}
		if l.Kind == Walk && prev.Kind == Walk {
			t.Fatalf("two walks in a row at leg %d", i)
		}
	}
}

func rideExists(n *Network, l Leg) bool {
	for ti := range n.Trips {
		t := &n.Trips[ti]
		if t.ID != l.TripID {
			continue
		}
		for _, shift := range []int32{0, DaySecs, -DaySecs} {
			for p := range t.Stops {
				if t.Stops[p].Stop != l.From || t.Stops[p].Dep+shift != l.Dep {
					continue
				}
				for r := p + 1; r < len(t.Stops); r++ {
					if t.Stops[r].Stop == l.To && t.Stops[r].Arr+shift == l.Arr {
						return true
					}
				}
			}
		}
	}
	return false
}

func contains(xs []int32, v int32) bool {
	for _, x := range xs {
		if x == v {
			return true
		}
	}
	return false
}

// BenchmarkPlanLargeNetwork measures one query on a synthetic city of about
// 10,000 stops, 20,000 trips and roughly 300,000 hops.
func BenchmarkPlanLargeNetwork(b *testing.B) {
	r := rand.New(rand.NewSource(7))
	nb := NewBuilder()
	const ns = 10000
	for i := 0; i < ns; i++ {
		lat := 52 + r.Float64()*0.2
		lon := 4 + r.Float64()*0.3
		nb.AddStop(fmt.Sprintf("s%d", i), fmt.Sprintf("S%d", i), lat, lon)
	}
	nb.SetMaxWalk(300)
	nb.AddGeoFootpaths(300, 1.2)
	nb.SetService(Service{ID: "all", Weekdays: everyDay, From: 20000101, To: 20991231})
	for k := 0; k < 20000; k++ {
		cur := int32(r.Intn(DaySecs))
		var st []StopTime
		s := r.Intn(ns)
		for j := 0; j < 15; j++ {
			if j > 0 {
				cur += int32(60 + r.Intn(120))
			}
			st = append(st, StopTime{Stop: int32(s), Arr: cur, Dep: cur + 20})
			cur += 20
			s = (s + 1 + r.Intn(40)) % ns
		}
		nb.AddTrip(fmt.Sprintf("t%d", k), "r", "all", st)
	}
	n := nb.Build()
	q := Query{From: []int32{1}, To: []int32{9999}, Date: testDate, Depart: hm(8, 0), MinChange: 180}
	b.ResetTimer()
	for i := 0; i < b.N; i++ {
		n.Plan(q)
	}
}
