package main

import (
	"slices"
	"sort"
)

const never = int32(1<<31 - 1)

// Call is one scheduled visit of a trip to a stop. Times are seconds from
// midnight of the trip's service day and may exceed 24h.
type Call struct {
	Stop     int32
	Arr, Dep int32
	NoBoard  bool
	NoAlight bool
}

// Trip is a timetable shared by one or more runs.
type Trip struct {
	ID, Route, Headsign string
	Calls               []Call
}

// Run is one bus actually driving a trip: its times are shifted by Offset.
type Run struct {
	Trip   int32
	Offset int32
}

type departure struct{ time, run, pos int32 }

// Network is an immutable, query-ready timetable.
type Network struct {
	NStops int
	Trips  []Trip
	Runs   []Run
	deps   [][]departure // per stop, sorted by time
}

// NewNetwork indexes the departures. Times within each trip must not decrease.
func NewNetwork(nStops int, trips []Trip, runs []Run) *Network {
	n := &Network{NStops: nStops, Trips: trips, Runs: runs, deps: make([][]departure, nStops)}
	for r, run := range runs {
		calls := trips[run.Trip].Calls
		for p := 0; p+1 < len(calls); p++ {
			if c := calls[p]; !c.NoBoard {
				n.deps[c.Stop] = append(n.deps[c.Stop], departure{c.Dep + run.Offset, int32(r), int32(p)})
			}
		}
	}
	for _, d := range n.deps {
		slices.SortFunc(d, func(a, b departure) int { return int(a.time) - int(b.time) })
	}
	return n
}

// Leg is a ride on one bus, from call Board to call Alight of a run.
type Leg struct {
	Run, Board, Alight int32
}

type label struct {
	stop, arr int32
	prev      int32 // label we boarded from, -1 at an origin
	leg       Leg
}

// Plan finds the journey that arrives earliest at any of the targets, leaving
// any of the origins at or after start. Among equally early journeys it takes
// one with the fewest buses. Changing buses takes at least minChange seconds.
// It returns ok=false if no journey exists.
//
// Round k extends journeys of k-1 buses by one more bus. Each departure is
// boarded at most once and each trip segment is scanned at most once over the
// whole query, so the cost is linear in the size of the timetable (plus a
// binary search per improved stop).
func (n *Network) Plan(origins, targets []int32, start, minChange int32) (legs []Leg, arrival int32, ok bool) {
	isTarget := make([]bool, n.NStops)
	for _, t := range targets {
		isTarget[t] = true
	}
	for _, o := range origins {
		if isTarget[o] {
			return nil, start, true
		}
	}

	best := make([]int32, n.NStops)    // earliest known arrival per stop
	current := make([]int32, n.NStops) // label achieving it
	boarded := make([]int, n.NStops)   // deps[s][boarded[s]:] have been boarded
	for s := range best {
		best[s] = never
		boarded[s] = len(n.deps[s])
	}
	from := make([]int32, len(n.Runs)) // earliest call each run was boarded at
	for r, run := range n.Runs {
		from[r] = int32(len(n.Trips[run.Trip].Calls) - 1)
	}

	var labels []label
	var marked []int32 // stops improved in the previous round
	for _, o := range origins {
		if best[o] == never {
			best[o] = start
			current[o] = int32(len(labels))
			labels = append(labels, label{stop: o, arr: start, prev: -1})
			marked = append(marked, o)
		}
	}

	bestTarget, bestLabel := never, int32(-1)
	inNext := make([]bool, n.NStops)
	var from0 []int32 // labels of marked stops, frozen at the start of a round
	for len(marked) > 0 {
		from0 = from0[:0]
		for _, s := range marked {
			from0 = append(from0, current[s])
			inNext[s] = false
		}
		marked = marked[:0]

		for _, li := range from0 {
			l := labels[li]
			ready := l.arr
			if l.prev >= 0 {
				ready += minChange
			}
			deps := n.deps[l.stop]
			hi := boarded[l.stop]
			lo := sort.Search(hi, func(i int) bool { return deps[i].time >= ready })
			boarded[l.stop] = lo
			for _, d := range deps[lo:hi] {
				if d.time >= bestTarget {
					break
				}
				end := from[d.run]
				if d.pos >= end {
					continue // already riding this bus from here or earlier
				}
				from[d.run] = d.pos
				run := n.Runs[d.run]
				calls := n.Trips[run.Trip].Calls
				for p := d.pos + 1; p <= end; p++ {
					c := calls[p]
					at := c.Arr + run.Offset
					if at >= bestTarget {
						break
					}
					if c.NoAlight || at >= best[c.Stop] {
						continue
					}
					best[c.Stop] = at
					current[c.Stop] = int32(len(labels))
					labels = append(labels, label{c.Stop, at, li, Leg{d.run, d.pos, p}})
					if isTarget[c.Stop] {
						bestTarget, bestLabel = at, current[c.Stop]
					} else if !inNext[c.Stop] {
						inNext[c.Stop] = true
						marked = append(marked, c.Stop)
					}
				}
			}
		}
	}

	if bestLabel < 0 {
		return nil, 0, false
	}
	for i := bestLabel; labels[i].prev >= 0; i = labels[i].prev {
		legs = append(legs, labels[i].leg)
	}
	slices.Reverse(legs)
	return legs, bestTarget, true
}

// HasDeparture reports whether any bus can be boarded at stop at or after t.
func (n *Network) HasDeparture(stop, t int32) bool {
	d := n.deps[stop]
	return len(d) > 0 && d[len(d)-1].time >= t
}
