package main

import (
	"slices"
	"sort"
	"time"
)

// Leg is one bus ride, or a walk when Trip is nil. Times are seconds after
// midnight at the start of the travel date.
type Leg struct {
	Trip     *Trip
	From, To int32
	Dep, Arr int32
}

type Journey struct {
	Arrive int32
	Legs   []Leg
}

// label records how a stop was reached, linking back to the previous label.
type label struct {
	prev *label
	ride Leg
	walk *Leg // walk after the ride, or before the first bus
}

func (l *label) legs() []Leg {
	var out []Leg
	for ; l != nil; l = l.prev {
		if l.walk != nil {
			out = append(out, *l.walk)
		}
		if l.ride.Trip != nil {
			out = append(out, l.ride)
		}
	}
	slices.Reverse(out)
	return out
}

// Plan finds the earliest-arriving journey (fewest buses among equals) from any
// of the origins to any of the targets, leaving at or after depart on date.
// Timetables of the following days-1 days are searched too. nil means none exists.
//
// This is RAPTOR: round k finds everything reachable with k buses, and rounds
// continue until nothing improves, so there is no limit on the number of changes.
func (n *Network) Plan(origins, targets []int32, date time.Time, depart int32, days int) *Journey {
	isTarget := map[int32]bool{}
	for _, t := range targets {
		isTarget[t] = true
	}
	for _, o := range origins {
		if isTarget[o] {
			return &Journey{Arrive: depart}
		}
	}

	// Service days to consider, including earlier ones still running after midnight.
	first := -int(n.maxTime / day)
	var offsets []int32
	var active [][]bool
	for d := first; d < days; d++ {
		on := make([]bool, len(n.services))
		for i, s := range n.services {
			on[i] = !n.hasCalendar || s.runs(date.AddDate(0, 0, d))
		}
		offsets = append(offsets, int32(d)*day)
		active = append(active, on)
	}

	size := len(n.Stops)
	best := make([]int32, size)  // earliest time a bus can be boarded, any round
	ready := make([]int32, size) // the same, as found in the previous round
	found := make([]*label, size)
	prev := make([]*label, size)
	for i := range best {
		best[i], ready[i] = never, never
	}
	var marked []int32
	isMarked := make([]bool, size)
	improve := func(s, t int32, l *label) {
		if t < best[s] {
			best[s], found[s] = t, l
			if !isMarked[s] {
				isMarked[s] = true
				marked = append(marked, s)
			}
		}
	}

	arrive := never
	var winner *label

	for _, o := range origins {
		improve(o, depart, nil)
	}
	for _, o := range origins {
		for _, w := range n.walks[o] {
			t := depart + w.Plain
			l := &label{walk: &Leg{From: o, To: w.To, Dep: depart, Arr: t}}
			if isTarget[w.To] && t < arrive {
				arrive, winner = t, l
			}
			improve(w.To, t, l)
		}
	}

	// Called when a passenger gets off a bus at stop s.
	alight := func(s int32, ride Leg, from *label) {
		t := ride.Arr
		if t >= arrive {
			return
		}
		if isTarget[s] {
			arrive, winner = t, &label{prev: from, ride: ride}
			return
		}
		if c := n.change[s]; c != never && t+c < best[s] {
			improve(s, t+c, &label{prev: from, ride: ride})
		}
		for _, w := range n.walks[s] {
			end, board := t+w.Plain, t+w.Ride
			final := isTarget[w.To] && end < arrive
			if !final && board >= best[w.To] {
				continue
			}
			l := &label{prev: from, ride: ride, walk: &Leg{From: s, To: w.To, Dep: t, Arr: end}}
			if final {
				arrive, winner = end, l
			}
			improve(w.To, board, l)
		}
	}

	start := make([]int32, len(n.Patterns)) // first marked position per pattern
	for i := range start {
		start[i] = -1
	}
	var queue, last []int32
	for len(marked) > 0 {
		for _, s := range last {
			ready[s] = never
		}
		queue = queue[:0]
		for _, s := range marked {
			ready[s], prev[s], isMarked[s] = best[s], found[s], false
			if ready[s] >= arrive {
				continue
			}
			for _, pp := range n.at[s] {
				if start[pp.pat] < 0 {
					queue = append(queue, pp.pat)
					start[pp.pat] = pp.pos
				} else if pp.pos < start[pp.pat] {
					start[pp.pat] = pp.pos
				}
			}
		}
		last, marked = marked, last[:0]

		for _, id := range queue {
			p := n.Patterns[id]
			from := int(start[id])
			start[id] = -1
			for d, off := range offsets {
				on := active[d]
				trip := len(p.Trips) // index of the trip being ridden; len = none
				var boardStop, boardTime int32
				var boardLabel *label
				for i := from; i < len(p.Calls); i++ {
					c := p.Calls[i]
					if trip < len(p.Trips) && !c.NoDrop {
						t := p.Trips[trip]
						alight(c.Stop, Leg{Trip: t, From: boardStop, To: c.Stop, Dep: boardTime, Arr: t.Calls[i].Arr + off}, boardLabel)
					}
					r := ready[c.Stop]
					if r == never || c.NoPick || i == len(p.Calls)-1 {
						continue
					}
					// Is there an earlier trip that can be caught here?
					j := sort.Search(trip, func(j int) bool { return p.Trips[j].Calls[i].Dep+off >= r })
					for j < trip && !on[p.Trips[j].Service] {
						j++
					}
					if j < trip {
						trip = j
						boardStop, boardTime, boardLabel = c.Stop, p.Trips[j].Calls[i].Dep+off, prev[c.Stop]
					}
				}
			}
		}
	}
	if arrive == never {
		return nil
	}
	return &Journey{Arrive: arrive, Legs: winner.legs()}
}
