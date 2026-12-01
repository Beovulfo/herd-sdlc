package main

import (
	"fmt"
	"maps"
	"math/rand"
	"slices"
	"testing"
	"testing/fstest"
	"time"
)

type world struct {
	in     *Input
	change int32
	walk   map[[2]int32]int32 // allowed walks between different stops
	same   []int32            // same-stop change time, -1 forbidden
	date   time.Time
	days   int
}

func randomWorld(r *rand.Rand) *world {
	w := &world{in: &Input{}, change: int32(r.Intn(4) * 60), walk: map[[2]int32]int32{},
		date: time.Date(2026, 12, 1+r.Intn(7), 0, 0, 0, 0, time.UTC), days: r.Intn(3)}
	ns := 4 + r.Intn(10)
	for i := 0; i < ns; i++ {
		s := Stop{ID: fmt.Sprint(i)}
		w.same = append(w.same, w.change)
		w.in.Stops = append(w.in.Stops, s)
	}
	// One station with two platforms.
	w.in.Stops = append(w.in.Stops, Stop{ID: "station"})
	w.same = append(w.same, w.change)
	if r.Intn(2) == 0 {
		w.in.Stops[0].Parent, w.in.Stops[1].Parent = "station", "station"
		w.walk[[2]int32{0, 1}], w.walk[[2]int32{1, 0}] = 0, 0
	}
	for i := r.Intn(8); i > 0; i-- {
		a, b := int32(r.Intn(ns)), int32(r.Intn(ns))
		t := Transfer{From: a, To: b, Type: []int{0, 2, 2, 3}[r.Intn(4)], Min: r.Intn(600)}
		// Repeated pairs: the later row wins, in the world as in the planner.
		w.in.Transfers = append(w.in.Transfers, t)
		v := int32(0)
		if t.Type == 2 {
			v = int32(t.Min)
		}
		switch {
		case a == b && t.Type == 3:
			w.same[a] = -1
		case a == b:
			w.same[a] = max(w.change, v)
		case t.Type == 3:
			delete(w.walk, [2]int32{a, b})
		default:
			w.walk[[2]int32{a, b}] = v
		}
	}
	for i := 0; i < 3; i++ {
		s := Service{Start: 20261201, End: 20261207 + r.Intn(5), Exceptions: map[int]bool{}}
		for d := range s.Weekdays {
			s.Weekdays[d] = r.Intn(3) > 0
		}
		s.Exceptions[20261201+r.Intn(8)] = r.Intn(2) == 0
		w.in.Services = append(w.in.Services, s)
	}
	var patterns [][]StopTime
	for i := 1 + r.Intn(6); i > 0; i-- {
		var p []StopTime
		for j := 2 + r.Intn(5); j > 0; j-- {
			p = append(p, StopTime{Stop: int32(r.Intn(ns)), NoPickup: r.Intn(10) == 0, NoDropoff: r.Intn(10) == 0})
		}
		patterns = append(patterns, p)
	}
	for i := r.Intn(40); i > 0; i-- {
		times := slices.Clone(patterns[r.Intn(len(patterns))])
		t := int32(r.Intn(30*60)) * 60
		if r.Intn(2) == 0 {
			t = int32(6*3600 + r.Intn(120)*60)
		}
		for j := range times {
			times[j].Arr = t
			t += int32(r.Intn(3) * r.Intn(3) * 60)
			times[j].Dep = t
			t += int32(r.Intn(15) * 60)
		}
		w.in.Trips = append(w.in.Trips, Trip{ID: fmt.Sprint("t", i), Service: int32(r.Intn(3)), Times: times})
	}
	return w
}

// brute is a naive reference: every round tries every trip on every day.
func (w *world) brute(origins, targets []int32, depart int32) (int32, int) {
	if slices.ContainsFunc(origins, func(o int32) bool { return slices.Contains(targets, o) }) {
		return depart, 0
	}
	ready := map[int32]int32{}
	put := func(m map[int32]int32, s, t int32) {
		if old, ok := m[s]; !ok || t < old {
			m[s] = t
		}
	}
	best, buses := never, 0
	for _, o := range origins {
		put(ready, o, depart)
		for k, v := range w.walk {
			if k[0] == o {
				put(ready, k[1], depart+v)
				if slices.Contains(targets, k[1]) {
					best = min(best, depart+v)
				}
			}
		}
	}
	for round := 1; round <= 60; round++ {
		next := map[int32]int32{}
		for s, t := range ready {
			next[s] = t
		}
		for _, trip := range w.in.Trips {
			for off := -3; off <= w.days; off++ {
				if !w.in.Services[trip.Service].ActiveOn(w.date.AddDate(0, 0, off)) {
					continue
				}
				shift := int32(off * daySec)
				on := false
				for _, c := range trip.Times {
					if on && !c.NoDropoff {
						arr, s := c.Arr+shift, c.Stop
						if slices.Contains(targets, s) && arr < best {
							best, buses = arr, round
						}
						if w.same[s] >= 0 {
							put(next, s, arr+w.same[s])
						}
						for k, v := range w.walk {
							if k[0] != s {
								continue
							}
							if slices.Contains(targets, k[1]) && arr+v < best {
								best, buses = arr+v, round
							}
							put(next, k[1], arr+max(v, w.change))
						}
					}
					if t, ok := ready[c.Stop]; ok && !c.NoPickup && t <= c.Dep+shift {
						on = true
					}
				}
			}
		}
		if maps.Equal(ready, next) {
			break
		}
		ready = next
	}
	return best, buses
}

// check verifies that every leg of a journey can really be travelled.
func (w *world) check(j *Journey, origins, targets []int32, depart int32) error {
	if len(j.Legs) == 0 {
		return nil
	}
	if !slices.Contains(origins, j.Legs[0].From) || !slices.Contains(targets, j.Legs[len(j.Legs)-1].To) {
		return fmt.Errorf("wrong endpoints")
	}
	at, clock, rode := j.Legs[0].From, depart, false
	walked := false
	for _, l := range j.Legs {
		if l.From != at {
			return fmt.Errorf("gap between legs")
		}
		if l.Walk {
			v, ok := w.walk[[2]int32{l.From, l.To}]
			if !ok || walked || l.Dep != clock || l.Arr != clock+v {
				return fmt.Errorf("bad walk")
			}
			at, clock, walked = l.To, l.Arr, true
			continue
		}
		need := clock // after a walk, checked below
		if rode && !walked {
			if w.same[at] < 0 {
				return fmt.Errorf("forbidden change")
			}
			need = clock + w.same[at]
		}
		if l.Dep < need || !w.rides(l) {
			return fmt.Errorf("bad ride %+v (need %d)", l, need)
		}
		at, clock, rode, walked = l.To, l.Arr, true, false
	}
	if clock != j.Arrival {
		return fmt.Errorf("arrival mismatch")
	}
	// Changes that involve walking must also respect the minimum change time.
	for i := 1; i+1 < len(j.Legs); i++ {
		a, b, c := j.Legs[i-1], j.Legs[i], j.Legs[i+1]
		if !a.Walk && b.Walk && !c.Walk && c.Dep-a.Arr < max(w.change, b.Arr-b.Dep) {
			return fmt.Errorf("walking change too tight")
		}
	}
	return nil
}

func (w *world) rides(l Leg) bool {
	for _, t := range w.in.Trips {
		for off := -3; off <= w.days && t.ID == l.TripID; off++ {
			shift := int32(off * daySec)
			for i, a := range t.Times {
				k := i + l.StopsRidden
				if k < len(t.Times) && a.Stop == l.From && a.Dep+shift == l.Dep && !a.NoPickup &&
					t.Times[k].Stop == l.To && t.Times[k].Arr+shift == l.Arr && !t.Times[k].NoDropoff &&
					w.in.Services[t.Service].ActiveOn(w.date.AddDate(0, 0, off)) {
					return true
				}
			}
		}
	}
	return false
}

func TestAgainstBruteForce(t *testing.T) {
	found, multi := 0, 0
	for seed := 0; seed < 4000; seed++ {
		r := rand.New(rand.NewSource(int64(seed)))
		w := randomWorld(r)
		n := NewNetwork(w.in, w.change)
		ns := len(w.in.Stops) - 1
		for q := 0; q < 10; q++ {
			o := []int32{int32(r.Intn(ns))}
			d := []int32{int32(r.Intn(ns))}
			if r.Intn(4) == 0 {
				o, d = append(o, int32(r.Intn(ns))), append(d, int32(r.Intn(ns)))
			}
			dep := int32(r.Intn(24*60)) * 60
			if r.Intn(2) == 0 {
				dep = int32(6*3600 + r.Intn(60)*60)
			}
			want, buses := w.brute(o, d, dep)
			j := n.Plan(o, d, w.date, dep, w.days)
			if (j == nil) != (want == never) {
				t.Fatalf("seed %d q %d: found=%v, want arrival %d", seed, q, j != nil, want)
			}
			if j == nil {
				continue
			}
			found++
			if j.Buses() > 1 {
				multi++
			}
			if j.Arrival != want || j.Buses() != buses {
				t.Fatalf("seed %d q %d: arrival %d with %d buses, want %d with %d", seed, q, j.Arrival, j.Buses(), want, buses)
			}
			if err := w.check(j, o, d, dep); err != nil {
				t.Fatalf("seed %d q %d: %v: %+v", seed, q, err, j.Legs)
			}
			if !n.Connected(o, d) {
				t.Fatalf("seed %d q %d: journey exists but Connected is false", seed, q)
			}
		}
	}
	t.Logf("%d journeys compared, %d with changes", found, multi)
}

func TestLoader(t *testing.T) {
	f := func(s string) *fstest.MapFile { return &fstest.MapFile{Data: []byte(s)} }
	in, err := loadFS(fstest.MapFS{
		"stops.txt":  f("\ufeffstop_id,stop_name\na,A\nb,B\nc,C\n"),
		"routes.txt": f("route_id,route_short_name\nr,7\n"),
		"trips.txt":  f("route_id,service_id,trip_id\nr,s,good\nr,s,backwards\nr,s,freq\n"),
		"stop_times.txt": f("trip_id,arrival_time,departure_time,stop_id,stop_sequence\n" +
			"good,25:20:00,25:20:00,c,30\ngood,25:00:00,25:00:00,a,10\ngood,,,b,20\n" +
			"backwards,09:00:00,09:00:00,a,1\nbackwards,08:00:00,08:00:00,b,2\n" +
			"freq,00:00:00,00:00:00,a,1\nfreq,00:05:00,00:05:00,b,2\n"),
		"frequencies.txt":    f("trip_id,start_time,end_time,headway_secs\nfreq,06:00:00,07:00:00,1200\n"),
		"calendar_dates.txt": f("service_id,date,exception_type\ns,20261201,1\n"),
	})
	if err != nil {
		t.Fatal(err)
	}
	if len(in.Trips) != 4 { // three frequency departures and the good trip
		t.Fatalf("got %d trips", len(in.Trips))
	}
	if got := in.Trips[3].Times[1].Arr; got != 25*3600+600 {
		t.Fatalf("interpolated time %d", got)
	}
	n := NewNetwork(in, 180)
	// 25:00 on 1 December is 01:00 on 2 December.
	j := n.Plan([]int32{0}, []int32{2}, time.Date(2026, 12, 2, 0, 0, 0, 0, time.UTC), 1800, 0)
	if j == nil || j.Arrival != 3600+1200 {
		t.Fatalf("overnight journey: %+v", j)
	}
}
