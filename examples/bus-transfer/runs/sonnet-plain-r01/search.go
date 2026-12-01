package main

import (
	"slices"
	"sort"
	"time"
)

// Leg is a ride on one bus. Times are seconds from the start of the query date.
type Leg struct {
	Trip           int32
	From, To       int32 // stop indexes
	Dep, Arr       int32
	DepEst, ArrEst bool
}

type ride struct {
	conn int32
	day  int32 // service day relative to the query date
}

// label records one way of getting off a bus; prev chains back to the origin.
type label struct {
	board, alight ride
	prev          int32 // -1: boarded at the origin
}

type mark struct{ ready, buses, label int32 }

type onboard struct {
	buses, prev int32 // buses == 0: not on this trip
	board       ride
}

// Search finds the journey from place `from` to place `to` that arrives earliest
// when leaving at or after `at`; among those, the one with the fewest changes,
// and among those, the one that leaves latest.
// change is the minimum seconds between buses and must be positive: that is what
// makes one pass in departure order exact, even with zero-duration hops.
// It looks at service days up to the day after the query date.
func (n *Network) Search(from, to int32, date time.Time, at, change int32) ([]Leg, bool) {
	if from == to {
		return nil, true
	}
	legs, departures, ok := n.scan(from, to, date, at, change)
	if !ok {
		return nil, false
	}
	// Leaving later can only make the result worse, so binary search the
	// departures from the origin for the last one that is still as good.
	arr, count := legs[len(legs)-1].Arr, len(legs)
	lo := sort.Search(len(departures), func(i int) bool { return departures[i] > legs[0].Dep })
	hi := len(departures)
	for lo < hi {
		mid := (lo + hi) / 2
		later, _, ok := n.scan(from, to, date, departures[mid], change)
		if ok && later[len(later)-1].Arr == arr && len(later) == count {
			legs, lo = later, mid+1
		} else {
			hi = mid
		}
	}
	return legs, true
}

// scan is one pass over the connections. It also returns, in order, the times
// at which buses can be boarded at the origin up to the arrival.
func (n *Network) scan(from, to int32, date time.Time, at, change int32) ([]Leg, []int32, bool) {
	// One cursor per service day that can still have buses running. They are
	// merged on the fly, so the timetable is never copied per day.
	type cursor struct {
		next   int
		offset int32
		day    int32
		active []int8 // per service: 0 unknown, 1 runs, -1 does not
		trips  []onboard
	}
	var cursors []*cursor
	for d := -(n.MaxTime / day); d <= 1; d++ {
		c := &cursor{offset: d * day, day: d, active: make([]int8, len(n.Services)), trips: make([]onboard, len(n.Trips))}
		c.next = sort.Search(len(n.Conns), func(i int) bool { return n.Conns[i].Dep+c.offset >= at })
		cursors = append(cursors, c)
	}

	// Per place: the useful (ready time, buses used) pairs; none dominates another.
	marks := make([][]mark, len(n.Stops))
	var labels []label
	var departures []int32
	bestArr, bestBuses, bestLabel := int32(1<<31-1), int32(1<<31-1), int32(-1)

	for {
		var c *cursor
		dep := int32(0)
		for _, x := range cursors {
			if x.next < len(n.Conns) {
				if d := n.Conns[x.next].Dep + x.offset; c == nil || d < dep {
					c, dep = x, d
				}
			}
		}
		if c == nil || dep > bestArr {
			break
		}
		i := int32(c.next)
		c.next++
		conn := &n.Conns[i]
		svc := n.Trips[conn.Trip].Service
		if c.active[svc] == 0 {
			c.active[svc] = -1
			if n.Active(svc, date.AddDate(0, 0, int(c.day))) {
				c.active[svc] = 1
			}
		}
		if c.active[svc] < 0 {
			continue
		}

		t := &c.trips[conn.Trip]
		if conn.Board { // is it better to get on here than to be already aboard?
			p := n.Stops[conn.From].Place
			buses, prev := int32(0), int32(-1)
			if p == from {
				buses = 1
				departures = append(departures, dep)
			} else {
				for _, m := range marks[p] {
					if m.ready <= dep && (buses == 0 || m.buses+1 < buses) {
						buses, prev = m.buses+1, m.label
					}
				}
			}
			if buses > 0 && (t.buses == 0 || buses < t.buses) {
				*t = onboard{buses: buses, prev: prev, board: ride{i, c.day}}
			}
		}
		if t.buses == 0 || !conn.Alight {
			continue
		}

		arr := conn.Arr + c.offset
		p := n.Stops[conn.To].Place
		if p == from || arr > bestArr {
			continue
		}
		if p == to {
			if arr < bestArr || t.buses < bestBuses {
				labels = append(labels, label{t.board, ride{i, c.day}, t.prev})
				bestArr, bestBuses, bestLabel = arr, t.buses, int32(len(labels)-1)
			}
			continue
		}
		ready := arr + change
		if slices.ContainsFunc(marks[p], func(m mark) bool { return m.ready <= ready && m.buses <= t.buses }) {
			continue
		}
		marks[p] = slices.DeleteFunc(marks[p], func(m mark) bool { return m.ready >= ready && m.buses >= t.buses })
		labels = append(labels, label{t.board, ride{i, c.day}, t.prev})
		marks[p] = append(marks[p], mark{ready, t.buses, int32(len(labels) - 1)})
	}

	if bestLabel < 0 {
		return nil, nil, false
	}
	var legs []Leg
	for l := bestLabel; l >= 0; l = labels[l].prev {
		b, a := n.Conns[labels[l].board.conn], n.Conns[labels[l].alight.conn]
		legs = append(legs, Leg{Trip: b.Trip, From: b.From, To: a.To,
			Dep: b.Dep + labels[l].board.day*day, Arr: a.Arr + labels[l].alight.day*day,
			DepEst: b.DepEst, ArrEst: a.ArrEst})
	}
	slices.Reverse(legs)
	return legs, departures, true
}

// Linked reports whether buses lead from one place to another at all, ignoring
// times and dates. It is used to explain why a search failed.
func (n *Network) Linked(from, to int32) bool {
	reached := make([]bool, len(n.Stops))
	reached[from] = true
	aboard := make([]bool, len(n.Trips))
	for changed := true; changed && !reached[to]; {
		changed = false
		for i := range n.Conns {
			c := &n.Conns[i]
			if c.Board && reached[n.Stops[c.From].Place] {
				aboard[c.Trip] = true
			}
			if p := n.Stops[c.To].Place; aboard[c.Trip] && c.Alight && !reached[p] {
				reached[p], changed = true, true
			}
		}
	}
	return reached[to]
}
