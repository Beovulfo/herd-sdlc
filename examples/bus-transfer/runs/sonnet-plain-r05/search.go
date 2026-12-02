package main

import (
	"math"
	"slices"
	"sort"
	"time"
)

const never = int32(math.MaxInt32)

// Leg is a bus ride (Trip >= 0) or a walk between stops (Trip == -1).
// Times are seconds from midnight of the query date.
type Leg struct {
	Trip           int32
	From, To       int32
	Depart, Arrive int32
}

type Journey struct {
	Arrive int32
	Legs   []Leg // empty if already at the destination
}

type Query struct {
	From, To  []int32
	Date      time.Time
	Depart    int32 // seconds from midnight of Date
	MinChange int32 // minimum seconds needed to change buses
}

// ride is one bus leg; prev is the ride before it (-1 for the first).
type ride struct {
	trip, board, alight, day, prev int32
}

type improved struct{ stop, ready, ride int32 }

// Plan returns the earliest-arriving journey, and among those one with the
// fewest buses. It returns nil if none exists using services of Date (plus
// still-running earlier ones) or of the following day.
//
// It works in rounds: round k finds everything reachable with k buses. No
// assumption is made about timetables (overtaking, loops, zero-length hops are
// all fine). Each departure and each trip segment is examined at most once per
// service day, so a query is linear in the part of the timetable it touches.
func (n *Network) Plan(q Query) *Journey {
	firstDay := -(n.maxTime / daySec) // earlier days' trips may still be running
	const lastDay = 1
	days := int(lastDay - firstDay + 1)

	stops := len(n.Stops)
	ready := make([]int32, stops)     // earliest time a bus can be boarded here
	scanned := make([]int32, stops)   // departures at or after this are done
	readyRide := make([]int32, stops) // ride that produced ready, -1 = from origin
	queued := make([]bool, stops)
	for i := range ready {
		ready[i], scanned[i], readyRide[i] = never, never, -1
	}
	// boarded[day][trip]: earliest call at which the trip has been boarded.
	boarded := make([][]int32, days)
	active := make([]map[int32]bool, days)
	for d := range active {
		active[d] = map[int32]bool{}
	}
	isTarget := make([]bool, stops)
	for _, t := range q.To {
		isTarget[t] = true
	}

	best := never
	bestRide, bestFrom, bestTo := int32(-1), int32(-1), int32(-1)
	var rides []ride
	var next []int32

	mark := func(s, at, r int32) {
		if at >= ready[s] || at >= best {
			return
		}
		ready[s], readyRide[s] = at, r
		if !queued[s] {
			queued[s] = true
			next = append(next, s)
		}
	}
	arrive := func(at, r, from, to int32) {
		if at < best {
			best, bestRide, bestFrom, bestTo = at, r, from, to
		}
	}

	for _, o := range q.From {
		if isTarget[o] {
			return &Journey{Arrive: q.Depart}
		}
		mark(o, q.Depart, -1)
	}
	for _, o := range q.From {
		for _, w := range n.walks[o] {
			at := q.Depart + w.Secs
			if isTarget[w.To] {
				arrive(at, -1, o, w.To)
			}
			mark(w.To, at, -1)
		}
	}

	for len(next) > 0 {
		// Snapshot, so this round only extends journeys from the previous one.
		round := make([]improved, len(next))
		for i, s := range next {
			round[i] = improved{s, ready[s], readyRide[s]}
			queued[s] = false
		}
		next = next[:0]

		for _, m := range round {
			deps := n.deps[m.stop]
			until := scanned[m.stop]
			scanned[m.stop] = m.ready
			for d := 0; d < days; d++ {
				day := firstDay + int32(d)
				offset := day * daySec
				i := sort.Search(len(deps), func(i int) bool { return int64(deps[i].Time)+int64(offset) >= int64(m.ready) })
				for ; i < len(deps); i++ {
					dep := deps[i]
					at := dep.Time + offset
					if at >= until || at >= best {
						break
					}
					trip := &n.Trips[dep.Trip]
					run, known := active[d][trip.Service]
					if !known {
						run = n.runs(trip.Service, q.Date.AddDate(0, 0, int(day)))
						active[d][trip.Service] = run
					}
					if !run {
						continue
					}
					if boarded[d] == nil {
						boarded[d] = make([]int32, len(n.Trips))
						for t := range boarded[d] {
							boarded[d][t] = never
						}
					}
					prevBoard := boarded[d][dep.Trip]
					if dep.Index >= prevBoard {
						continue
					}
					boarded[d][dep.Trip] = dep.Index
					// Ride on, up to where an earlier boarding already covered.
					end := int32(len(trip.Calls) - 1)
					end = min(end, prevBoard)
					for j := dep.Index + 1; j <= end; j++ {
						c := trip.Calls[j]
						arr := c.Arr + offset
						if arr >= best {
							break
						}
						if c.NoAlight {
							continue
						}
						r := int32(len(rides))
						rides = append(rides, ride{dep.Trip, dep.Index, j, day, m.ride})
						if isTarget[c.Stop] {
							arrive(arr, r, -1, c.Stop)
							continue
						}
						if self := n.selfSecs[c.Stop]; self >= 0 {
							mark(c.Stop, arr+max(self, q.MinChange), r)
						}
						for _, w := range n.walks[c.Stop] {
							if isTarget[w.To] { // walking to the end is not a change
								arrive(arr+w.Secs, r, c.Stop, w.To)
							}
							mark(w.To, arr+max(w.Secs, q.MinChange), r)
						}
					}
				}
			}
		}
	}

	if best == never {
		return nil
	}
	return n.rebuild(q, rides, best, bestRide, bestFrom, bestTo)
}

// rebuild walks the ride chain backwards from the destination.
func (n *Network) rebuild(q Query, rides []ride, best, r, finalFrom, to int32) *Journey {
	j := &Journey{Arrive: best}
	if r < 0 { // walking only
		j.Legs = []Leg{{-1, finalFrom, to, q.Depart, best}}
		return j
	}
	times := func(r ride) Leg {
		calls := n.Trips[r.trip].Calls
		off := r.day * daySec
		return Leg{r.trip, calls[r.board].Stop, calls[r.alight].Stop, calls[r.board].Dep + off, calls[r.alight].Arr + off}
	}
	if finalFrom >= 0 {
		j.Legs = append(j.Legs, Leg{-1, finalFrom, to, times(rides[r]).Arrive, best})
	}
	for r >= 0 {
		leg := times(rides[r])
		j.Legs = append(j.Legs, leg)
		r = rides[r].prev
		if r >= 0 {
			if prev := times(rides[r]); prev.To != leg.From {
				j.Legs = append(j.Legs, Leg{-1, prev.To, leg.From, prev.Arrive, prev.Arrive + n.walkSecs(prev.To, leg.From)})
			}
		} else if !slices.Contains(q.From, leg.From) {
			o := n.originWalk(q.From, leg.From)
			j.Legs = append(j.Legs, Leg{-1, o, leg.From, q.Depart, q.Depart + n.walkSecs(o, leg.From)})
		}
	}
	slices.Reverse(j.Legs)
	return j
}

func (n *Network) walkSecs(a, b int32) int32 {
	for _, w := range n.walks[a] {
		if w.To == b {
			return w.Secs
		}
	}
	return never
}

// originWalk picks the origin with the shortest walk to stop s.
func (n *Network) originWalk(origins []int32, s int32) int32 {
	best, secs := origins[0], never
	for _, o := range origins {
		if w := n.walkSecs(o, s); w < secs {
			best, secs = o, w
		}
	}
	return best
}
