package main

import (
	"fmt"
	"math/rand"
	"slices"
	"testing"
	"time"
)

var monday = time.Date(2026, 6, 1, 0, 0, 0, 0, time.UTC)

// randomNetwork makes deliberately awkward timetables: loops, overtaking,
// zero-length hops, after-midnight trips, no-boarding stops and odd walks.
func randomNetwork(r *rand.Rand) *Network {
	n := &Network{MinChange: 1}
	stops := 3 + r.Intn(8)
	n.Stops = make([]Stop, stops)
	n.change = make([]int32, stops)
	n.walks = make([][]Walk, stops)
	for i := range n.Stops {
		n.Stops[i].ID = fmt.Sprint(i)
		n.change[i] = int32(1 + r.Intn(400))
		if r.Intn(10) == 0 {
			n.change[i] = -1
		}
		for j := range n.Stops {
			if i != j && r.Intn(12) == 0 {
				n.walks[i] = append(n.walks[i], Walk{int32(j), int32(1 + r.Intn(900))})
			}
		}
	}
	for _, days := range [][]time.Weekday{{0, 1, 2, 3, 4, 5, 6}, {time.Monday}, {time.Tuesday}, {time.Sunday}} {
		s := Service{Start: 20260101, End: 20261231}
		for _, d := range days {
			s.Weekdays[d] = true
		}
		n.Services = append(n.Services, s)
	}
	for t := 0; t < 1+r.Intn(25); t++ {
		trip := Trip{ID: fmt.Sprint(t), Service: int32(r.Intn(len(n.Services)))}
		// Coarse times produce many ties.
		at := int32(r.Intn(100)) * 900
		if r.Intn(3) == 0 {
			at = int32(r.Intn(8)) * 300
		}
		for p := 0; p < 2+r.Intn(6); p++ {
			dep := at + int32(r.Intn(2))*60
			trip.Times = append(trip.Times, StopTime{
				Stop: int32(r.Intn(stops)), Arr: at, Dep: dep,
				NoBoard: r.Intn(10) == 0, NoExit: r.Intn(10) == 0,
			})
			at = dep + int32(r.Intn(4))*300
		}
		n.Trips = append(n.Trips, trip)
	}
	n.build()
	return n
}

// bruteForce tries every ride with 0, 1, 2, ... buses. Slow but obvious.
func bruteForce(n *Network, from, to int32, date time.Time, depart, limit int) (arrive, buses int, ok bool) {
	const inf = 1 << 40
	ready := make([]int, len(n.Stops))
	for i := range ready {
		ready[i] = inf
	}
	arrive = inf
	ready[from] = depart
	for _, w := range n.walks[from] {
		at := depart + int(w.Seconds)
		ready[w.To] = min(ready[w.To], at)
		if w.To == to && at <= limit {
			arrive, buses = min(arrive, at), 0
		}
	}
	for k := 1; k <= 40; k++ {
		next := slices.Clone(ready)
		for day := -3; day <= 4; day++ {
			for _, t := range n.Trips {
				if !n.Services[t.Service].runsOn(date.AddDate(0, 0, day)) {
					continue
				}
				off := day * daySeconds
				on := false
				for _, s := range t.Times {
					at := int(s.Arr) + off
					if on && !s.NoExit && at <= limit {
						if s.Stop == to && at < arrive {
							arrive, buses = at, k
						}
						if c := n.change[s.Stop]; c >= 0 {
							next[s.Stop] = min(next[s.Stop], at+int(c))
						}
						for _, w := range n.walks[s.Stop] {
							a := at + int(w.Seconds)
							next[w.To] = min(next[w.To], a)
							if w.To == to && a <= limit && a < arrive {
								arrive, buses = a, k
							}
						}
					}
					dep := int(s.Dep) + off
					if !s.NoBoard && dep >= ready[s.Stop] && dep >= depart {
						on = true
					}
				}
			}
		}
		if slices.Equal(next, ready) {
			break
		}
		ready = next
	}
	return arrive, buses, arrive < inf
}

// check verifies that a journey can really be travelled.
func check(t *testing.T, n *Network, j *Journey, from, to int32, depart int) {
	t.Helper()
	at, free, rode := from, depart, false
	for i, l := range j.Legs {
		if l.From != at || l.Dep < depart {
			t.Fatalf("leg %d starts wrongly: %+v", i, j.Legs)
		}
		if l.Trip == nil {
			ok := false
			for _, w := range n.walks[l.From] {
				ok = ok || (w.To == l.To && l.Arr-l.Dep == int(w.Seconds))
			}
			if !ok || (i > 0 && (j.Legs[i-1].Trip == nil || l.Dep != j.Legs[i-1].Arr)) {
				t.Fatalf("bad walk: %+v", j.Legs)
			}
			free = l.Arr
		} else {
			need := free
			if rode && j.Legs[i-1].Trip != nil {
				c := n.change[l.From]
				if c < 0 {
					t.Fatalf("change where forbidden: %+v", j.Legs)
				}
				need = j.Legs[i-1].Arr + int(c)
			}
			if l.Dep < need || l.Arr < l.Dep {
				t.Fatalf("leg %d cannot be caught (ready %d): %+v", i, need, j.Legs)
			}
			rode, free = true, l.Arr
		}
		at = l.To
	}
	if at != to || free != j.Arrive {
		t.Fatalf("journey ends wrongly: %+v", j)
	}
}

func TestAgainstBruteForce(t *testing.T) {
	r := rand.New(rand.NewSource(1))
	found := 0
	for i := 0; i < 60000; i++ {
		n := randomNetwork(r)
		from := int32(r.Intn(len(n.Stops)))
		to := (from + 1 + int32(r.Intn(len(n.Stops)-1))) % int32(len(n.Stops))
		date := monday.AddDate(0, 0, r.Intn(7))
		depart := r.Intn(daySeconds)
		if r.Intn(2) == 0 {
			depart = r.Intn(3000)
		}
		horizon := time.Duration(1+r.Intn(48)) * time.Hour
		wantAt, wantBuses, want := bruteForce(n, from, to, date, depart, depart+int(horizon/time.Second))
		j, why := n.Plan([]int32{from}, []int32{to}, date, depart, horizon)
		if (why == Found) != want {
			t.Fatalf("case %d: found=%v (reason %d), brute force found=%v", i, why == Found, why, want)
		}
		if !want {
			continue
		}
		found++
		buses := 0
		for _, l := range j.Legs {
			if l.Trip != nil {
				buses++
			}
		}
		if j.Arrive != wantAt || buses != wantBuses {
			t.Fatalf("case %d: got arrive %d with %d buses, want %d with %d: %+v", i, j.Arrive, buses, wantAt, wantBuses, j.Legs)
		}
		check(t, n, j, from, to, depart)
	}
	t.Logf("%d journeys compared", found)
	if found < 5000 {
		t.Fatal("too few reachable cases to mean much")
	}
}
