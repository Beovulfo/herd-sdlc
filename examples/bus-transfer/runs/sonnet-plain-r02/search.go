package main

import (
	"math"
	"slices"
	"sort"
	"time"
)

const never = int32(math.MaxInt32)

// Leg is a bus ride, or a walk when Trip is nil. Times are seconds after
// midnight at the start of the query date (and may exceed 24h).
type Leg struct {
	From, To int32
	Dep, Arr int32
	Trip     *Trip
}

type Journey struct {
	Depart, Arrive int32
	Legs           []Leg // empty when origin and destination are the same
}

type ride struct {
	trip               *Trip
	from, to, dep, arr int32
}

type from struct{ stop, dep, arr int32 } // a walk that made a stop boardable

type round struct {
	rides map[int32]ride // by alighting stop
	ready map[int32]from // by boarding stop
}

// Search returns the journey from any of the origins to any of the destinations
// that arrives earliest, and among those the one with the fewest buses.
// depart is seconds after midnight of date. Timetables of date and of the
// following daysAhead days are considered. ok is false if there is no journey.
//
// This is RAPTOR (Delling, Pajor, Werneck): round k finds the best arrivals
// that use k buses.
func (n *Network) Search(origins, dests []int32, date time.Time, depart int32, daysAhead int) (Journey, bool) {
	for _, o := range origins {
		if slices.Contains(dests, o) {
			return Journey{Depart: depart, Arrive: depart}, true
		}
	}

	// Service days that can matter, including earlier ones whose trips run past midnight.
	first := -int(n.MaxTime / day)
	nd := daysAhead - first + 1
	active := make([][]bool, nd)
	for d := range active {
		dt := date.AddDate(0, 0, first+d)
		active[d] = make([]bool, len(n.Services))
		for s := range n.Services {
			active[d][s] = n.Services[s].RunsOn(dt)
		}
	}

	ns := len(n.Stops)
	bestArr := make([]int32, ns) // earliest arrival by bus
	ready := make([]int32, ns)   // earliest time a bus can be boarded
	for i := range bestArr {
		bestArr[i], ready[i] = never, never
	}
	egress := map[int32]int32{} // stops from which the destination is reached, with walking time
	for _, d := range dests {
		egress[d] = 0
	}
	// Footpaths may be one-way, so look for walks that end at a destination.
	for s := range n.walks {
		for _, w := range n.walks[s] {
			if slices.Contains(dests, w.to) {
				if old, ok := egress[int32(s)]; !ok || w.secs < old {
					egress[int32(s)] = w.secs
				}
			}
		}
	}

	best, bestRound, bestStop := never, -1, int32(-1)
	var finalWalk *Leg
	r0 := round{ready: map[int32]from{}}
	var marked []int32
	isMarked := make([]bool, ns)
	mark := func(s int32) {
		if !isMarked[s] {
			isMarked[s] = true
			marked = append(marked, s)
		}
	}
	for _, o := range origins {
		ready[o] = depart
		mark(o)
	}
	for _, o := range origins {
		for _, w := range n.walks[o] {
			t := depart + w.secs
			if slices.Contains(dests, w.to) && t < best {
				best, bestRound = t, 0
				finalWalk = &Leg{From: o, To: w.to, Dep: depart, Arr: t}
			}
			if t < ready[w.to] {
				ready[w.to] = t
				r0.ready[w.to] = from{o, depart, t}
				mark(w.to)
			}
		}
	}
	rounds := []round{r0}

	start := make([]int32, len(n.Patterns)) // first position to scan, -1 = not queued
	for i := range start {
		start[i] = -1
	}
	type aboard struct {
		trip       int // index in pattern, len(trips) = not aboard
		board, dep int32
	}
	cur := make([]aboard, nd)
	var queue []int32

	for k := 1; len(marked) > 0; k++ {
		queue = queue[:0]
		for _, s := range marked {
			isMarked[s] = false
			for _, v := range n.visits[s] {
				if start[v.pattern] < 0 {
					queue = append(queue, v.pattern)
					start[v.pattern] = v.pos
				} else if v.pos < start[v.pattern] {
					start[v.pattern] = v.pos
				}
			}
		}
		marked = marked[:0]
		r := round{rides: map[int32]ride{}, ready: map[int32]from{}}

		for _, pid := range queue {
			p := &n.Patterns[pid]
			for d := range cur {
				cur[d].trip = len(p.Trips)
			}
			for i := int(start[pid]); i < len(p.Stops); i++ {
				s := p.Stops[i]
				// One trip is tracked per service day: trips of different days may overtake.
				for d := range cur {
					c := &cur[d]
					off := int32(first+d) * day
					if c.trip < len(p.Trips) && !p.NoOff[i] {
						t := p.Trips[c.trip]
						if a := t.Times[i].Arr + off; a < bestArr[s] && a < best {
							bestArr[s] = a
							r.rides[s] = ride{t, p.Stops[c.board], s, c.dep, a}
							mark(s)
							if w, ok := egress[s]; ok && a+w < best {
								best, bestRound, bestStop = a+w, k, s
								finalWalk = nil
							}
						}
					}
					if p.NoBoard[i] || ready[s] >= best || i == len(p.Stops)-1 {
						continue
					}
					// Can an earlier trip of this day be caught here?
					at := ready[s] - off
					if c.trip < len(p.Trips) && at > p.Trips[c.trip].Times[i].Dep {
						continue
					}
					j := sort.Search(c.trip, func(j int) bool { return p.Trips[j].Times[i].Dep >= at })
					for j < c.trip && !active[d][p.Trips[j].Service] {
						j++
					}
					if j < c.trip {
						*c = aboard{j, int32(i), p.Trips[j].Times[i].Dep + off}
					}
				}
			}
			start[pid] = -1
		}

		// Changes: only now, so that this round boarded using earlier rounds only.
		reached := marked
		marked = nil
		for _, s := range reached {
			isMarked[s] = false
		}
		for _, s := range reached {
			a := bestArr[s]
			relax := func(to, t int32) {
				if t < ready[to] {
					ready[to] = t
					r.ready[to] = from{s, a, t}
					mark(to)
				}
			}
			if c := n.change[s]; c >= 0 {
				relax(s, a+c)
			}
			for _, w := range n.walks[s] {
				relax(w.to, a+max(w.secs, n.minWalk))
			}
		}
		rounds = append(rounds, r)
	}

	if bestRound < 0 {
		return Journey{}, false
	}
	j := Journey{Depart: depart, Arrive: best}
	if finalWalk != nil {
		j.Legs = []Leg{*finalWalk}
		return j, true
	}

	// Walk the labels backwards.
	if w := egress[bestStop]; !slices.Contains(dests, bestStop) {
		for _, x := range n.walks[bestStop] {
			if x.secs == w && slices.Contains(dests, x.to) {
				j.Legs = append(j.Legs, Leg{From: bestStop, To: x.to, Dep: best - w, Arr: best})
				break
			}
		}
	}
	stop := bestStop
	for k := bestRound; k > 0; k-- {
		rd := rounds[k].rides[stop]
		j.Legs = append(j.Legs, Leg{From: rd.from, To: rd.to, Dep: rd.dep, Arr: rd.arr, Trip: rd.trip})
		stop = rd.from
		// Find how the boarding stop was reached: the latest earlier round that set it.
		for k > 1 {
			if f, ok := rounds[k-1].ready[stop]; ok {
				if f.stop != stop {
					j.Legs = append(j.Legs, Leg{From: f.stop, To: stop, Dep: f.dep, Arr: f.arr})
					stop = f.stop
				}
				break
			}
			k--
		}
	}
	if f, ok := rounds[0].ready[stop]; ok && !slices.Contains(origins, stop) {
		j.Legs = append(j.Legs, Leg{From: f.stop, To: stop, Dep: f.dep, Arr: f.arr})
	}
	slices.Reverse(j.Legs)
	return j, true
}
