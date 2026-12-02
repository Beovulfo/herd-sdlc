package main

import (
	"slices"
	"sort"
	"time"
)

// Leg is one bus ride or one walk. Times are seconds after the start of the
// query date and may exceed 24h.
type Leg struct {
	Walk           bool
	From, To       int32
	Depart, Arrive int32
	Pattern        int32 // bus legs only
	Trip           int32
}

type Journey struct {
	Origin  int32
	Arrival int32
	Legs    []Leg // empty if origin and destination are the same
}

func (j *Journey) Buses() (n int) {
	for _, l := range j.Legs {
		if !l.Walk {
			n++
		}
	}
	return
}

// label records how a stop was reached, so the journey can be rebuilt.
type label struct {
	prev int32 // label that made boarding possible, -1 at the origin
	leg  Leg
}

type scanDay struct {
	date   time.Time
	shift  int32  // added to trip times to express them relative to the query date
	active []bool // per service
}

// Plan returns the journey from any of the origin stops to any of the
// destination stops that arrives earliest, leaving no sooner than depart
// seconds after midnight on date. Among equally early journeys it picks one
// with the fewest buses. It returns nil if there is none.
//
// It considers trips of service days up to the day after date.
//
// This is the RAPTOR algorithm: round k finds everything reachable with k
// buses, and rounds continue until nothing improves.
func (n *Network) Plan(origins, destinations []int32, date time.Time, depart int32) *Journey {
	isDest := make([]bool, len(n.Stops))
	for _, d := range destinations {
		isDest[d] = true
	}
	for _, o := range origins {
		if isDest[o] {
			return &Journey{Origin: o, Arrival: depart}
		}
	}

	var days []scanDay
	for off := -int(n.maxTime / daySeconds); off <= 1; off++ {
		d := scanDay{date: date.AddDate(0, 0, off), shift: int32(off * daySeconds), active: make([]bool, len(n.Services))}
		for i := range n.Services {
			d.active[i] = n.Services[i].runsOn(d.date)
		}
		days = append(days, d)
	}

	size := len(n.Stops)
	ready := filled(size, never)     // earliest time one can board here, as of the previous round
	nextReady := filled(size, never) // the same, being built in this round
	readyBy := make([]int32, size)   // label behind ready
	nextBy := make([]int32, size)    // label behind nextReady
	busArr := filled(size, never)    // earliest arrival here by bus
	isMarked := make([]bool, size)
	var marked []int32
	var labels []label

	best, bestLabel := never, int32(-1)

	setReady := func(s, t, by int32) {
		if t < nextReady[s] {
			nextReady[s], nextBy[s] = t, by
			if !isMarked[s] {
				isMarked[s] = true
				marked = append(marked, s)
			}
		}
	}
	addLabel := func(prev int32, leg Leg) int32 {
		labels = append(labels, label{prev, leg})
		return int32(len(labels) - 1)
	}

	// Round 0: the origin, and anywhere one can walk to from it.
	// All origins first, so that none is reached by walking from another.
	for _, o := range origins {
		setReady(o, depart, -1)
	}
	for _, o := range origins {
		for _, w := range n.walks[o] {
			at := depart + w.Seconds
			l := addLabel(-1, Leg{Walk: true, From: o, To: w.To, Depart: depart, Arrive: at})
			setReady(w.To, at, l)
			if isDest[w.To] && at < best {
				best, bestLabel = at, l
			}
		}
	}

	queued := filled(len(n.Patterns), never) // first position to scan from
	var queue []int32

	for len(marked) > 0 {
		queue = queue[:0]
		for _, s := range marked {
			isMarked[s] = false
			ready[s], readyBy[s] = nextReady[s], nextBy[s]
			if ready[s] >= best {
				continue
			}
			for _, pp := range n.served[s] {
				if queued[pp.pattern] == never {
					queue = append(queue, pp.pattern)
				}
				queued[pp.pattern] = min(queued[pp.pattern], pp.pos)
			}
		}
		marked = marked[:0]

		for _, pi := range queue {
			p := &n.Patterns[pi]
			from := int(queued[pi])
			queued[pi] = never
			last := &p.Trips[len(p.Trips)-1]
			for di := range days {
				day := &days[di]
				if last.Dep[len(last.Dep)-1]+day.shift < depart {
					continue // everything on this day has already gone
				}
				trip := len(p.Trips) // none boarded yet
				var boardedAt int
				var boardedBy int32
				for i := from; i < len(p.Stops); i++ {
					s := p.Stops[i]
					if trip < len(p.Trips) && p.CanExit[i] {
						t := &p.Trips[trip]
						at := t.Arr[i] + day.shift
						if at < busArr[s] && at < best {
							busArr[s] = at
							bs := p.Stops[boardedAt]
							l := addLabel(boardedBy, Leg{From: bs, To: s, Depart: t.Dep[boardedAt] + day.shift, Arrive: at, Pattern: pi, Trip: int32(trip)})
							if isDest[s] {
								best, bestLabel = at, l
							}
							if n.change[s] != never {
								setReady(s, at+n.change[s], l)
							}
							for _, w := range n.walks[s] {
								wa := at + w.Seconds
								wl := addLabel(l, Leg{Walk: true, From: s, To: w.To, Depart: at, Arrive: wa})
								if isDest[w.To] && wa < best {
									best, bestLabel = wa, wl
								}
								setReady(w.To, at+max(w.Seconds, n.minChange), wl)
							}
						}
					}
					// Can an earlier trip be caught here?
					r := ready[s]
					if r == never || !p.CanBoard[i] || (trip < len(p.Trips) && r > p.Trips[trip].Dep[i]+day.shift) {
						continue
					}
					want := r - day.shift
					j := sort.Search(trip, func(k int) bool { return p.Trips[k].Dep[i] >= want })
					for j < trip && !day.active[p.Trips[j].Service] {
						j++
					}
					if j < trip {
						trip, boardedAt, boardedBy = j, i, readyBy[s]
					}
				}
			}
		}
	}

	if best == never {
		return nil
	}
	j := &Journey{Arrival: best}
	for l := bestLabel; l >= 0; l = labels[l].prev {
		j.Legs = append(j.Legs, labels[l].leg)
	}
	slices.Reverse(j.Legs)
	j.Origin = j.Legs[0].From
	return j
}

// Connected reports whether the destination could be reached at all if
// timetables were ignored. It is used to explain why there is no journey.
func (n *Network) Connected(origins, destinations []int32) bool {
	isDest := make([]bool, len(n.Stops))
	for _, d := range destinations {
		isDest[d] = true
	}
	seen := make([]bool, len(n.Stops))
	var todo []int32
	visit := func(s int32) {
		if !seen[s] {
			seen[s] = true
			todo = append(todo, s)
		}
	}
	for _, o := range origins {
		visit(o)
		for _, w := range n.walks[o] {
			visit(w.To)
		}
	}
	scanned := filled(len(n.Patterns), never)
	for len(todo) > 0 {
		s := todo[len(todo)-1]
		todo = todo[:len(todo)-1]
		if isDest[s] {
			return true
		}
		for _, pp := range n.served[s] {
			p := &n.Patterns[pp.pattern]
			if !p.CanBoard[pp.pos] || pp.pos >= scanned[pp.pattern] {
				continue
			}
			end := min(int(scanned[pp.pattern]), len(p.Stops)-1)
			scanned[pp.pattern] = pp.pos
			for i := int(pp.pos) + 1; i <= end; i++ {
				if p.CanExit[i] {
					to := p.Stops[i]
					visit(to)
					for _, w := range n.walks[to] {
						visit(w.To)
					}
				}
			}
		}
	}
	return false
}

func filled(n int, v int32) []int32 {
	s := make([]int32, n)
	for i := range s {
		s[i] = v
	}
	return s
}
