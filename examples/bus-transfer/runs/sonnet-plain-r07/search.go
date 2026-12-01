package main

// RAPTOR: round k finds the earliest arrivals using at most k buses.

import (
	"math"
	"slices"
	"time"
)

type Leg struct {
	Walk           bool
	From, To       int32
	Depart, Arrive int64 // Unix seconds
	Route, TripID  string
	Stops          int // stops travelled
}

type Journey struct {
	Legs   []Leg
	Arrive int64
}

const never = int64(math.MaxInt64)

type ride struct {
	prev          *ride // previous bus, nil for the first
	pattern       int32
	trip, day     int // index into trips; index into the searched days
	board, alight int32
}

type boarding struct {
	time  int64
	after *ride // bus left before walking here; nil = from the origin
	from  int32 // stop that bus (or the traveller) was at
	walk  int32
}

type day struct {
	num  int
	base int64 // Unix time of the service day's 00:00 (noon minus 12h)
}

func (n *Network) days(depart int64, horizonDays int) []day {
	y, m, d := time.Unix(depart, 0).In(n.loc).Date()
	back := int(n.maxTime)/minDay + 1
	var out []day
	for i := -back; i <= horizonDays; i++ {
		noon := time.Date(y, m, d+i, 12, 0, 0, 0, n.loc)
		num := int(time.Date(y, m, d+i, 0, 0, 0, 0, time.UTC).Unix() / 86400)
		out = append(out, day{num, noon.Unix() - 12*3600})
	}
	return out
}

// earliest finds the first trip of p that can be boarded at pos at or after t.
func (n *Network) earliest(p *Pattern, pos int, t int64, days []day) (trip, di int, ok bool) {
	last := int64(p.trips[len(p.trips)-1].dep[pos])
	for di, d := range days {
		if d.base+last < t {
			continue
		}
		i, _ := slices.BinarySearchFunc(p.trips, t-d.base, func(x Trip, v int64) int {
			if int64(x.dep[pos]) < v {
				return -1
			}
			return 1
		})
		for ; i < len(p.trips); i++ {
			if n.services[p.trips[i].Service].runs(d.num) {
				return i, di, true
			}
		}
	}
	return 0, 0, false
}

// Search returns the journey arriving earliest (then with fewest buses) from
// any of the origin stops to any of the destination stops, or nil.
func (n *Network) Search(from, to []int32, depart int64, horizonDays int) *Journey {
	days := n.days(depart, horizonDays)
	limit := depart + int64(horizonDays)*86400
	size := len(n.Stops)
	ready := make([]boarding, size) // earliest time a bus can be boarded
	bestArr := make([]int64, size)  // earliest arrival by bus
	for i := range ready {
		ready[i].time, bestArr[i] = never, never
	}
	isTarget := make([]bool, size)
	for _, s := range to {
		isTarget[s] = true
	}

	best := limit + 1 // arrival to beat
	var bestRide *ride
	var bestFrom, bestTo int32 = -1, -1
	var bestWalk int32

	var marked []int32
	isMarked := make([]bool, size)
	setReady := func(s int32, b boarding) {
		if b.time < ready[s].time && b.time < best {
			ready[s] = b
			if !isMarked[s] {
				isMarked[s] = true
				marked = append(marked, s)
			}
		}
	}
	finish := func(t int64, r *ride, at, dest int32, walk int32) {
		if t < best {
			best, bestRide, bestFrom, bestTo, bestWalk = t, r, at, dest, walk
		}
	}

	for _, s := range from {
		if isTarget[s] {
			return &Journey{Arrive: depart}
		}
		setReady(s, boarding{depart, nil, s, 0})
		for _, c := range n.changes[s] {
			setReady(c.to, boarding{depart + int64(c.walk), nil, s, c.walk})
			if isTarget[c.to] {
				finish(depart+int64(c.walk), nil, s, c.to, c.walk)
			}
		}
	}

	queue := map[int32]int32{} // pattern -> first position to scan
	var order []int32
	pending := map[int32]*ride{} // best new arrival per stop this round
	var arrived []int32
	for len(marked) > 0 {
		clear(queue)
		order = order[:0]
		for _, s := range marked {
			isMarked[s] = false
			for _, v := range n.visits[s] {
				if p, ok := queue[v.pattern]; !ok {
					queue[v.pattern] = v.pos
					order = append(order, v.pattern)
				} else if v.pos < p {
					queue[v.pattern] = v.pos
				}
			}
		}
		marked = marked[:0]
		clear(pending)
		arrived = arrived[:0]

		for _, pi := range order {
			p := &n.patterns[pi]
			cur, curDay, on := 0, 0, false
			var board int32
			var prev *ride
			for i := int(queue[pi]); i < len(p.stops); i++ {
				s := p.stops[i]
				if on && p.drop[i] {
					t := days[curDay].base + int64(p.trips[cur].arr[i])
					if t < bestArr[s] && t < best {
						bestArr[s] = t
						r := &ride{prev, pi, cur, curDay, board, int32(i)}
						if _, ok := pending[s]; !ok {
							arrived = append(arrived, s)
						}
						pending[s] = r
						if isTarget[s] {
							finish(t, r, s, s, 0)
						}
					}
				}
				b := &ready[s]
				if b.time == never || !p.pickup[i] || i == len(p.stops)-1 {
					continue
				}
				if on && b.time > days[curDay].base+int64(p.trips[cur].dep[i]) {
					continue
				}
				if t, d, ok := n.earliest(p, i, b.time, days); ok && (!on || d < curDay || (d == curDay && t < cur)) {
					cur, curDay, on, board, prev = t, d, true, int32(i), b.after
				}
			}
		}

		// Changes are applied after the round, so each round adds one bus.
		for _, s := range arrived {
			r, t := pending[s], bestArr[s]
			for _, c := range n.changes[s] {
				if isTarget[c.to] && c.to != s {
					finish(t+int64(c.walk), r, s, c.to, c.walk)
				}
				setReady(c.to, boarding{t + int64(c.need), r, s, c.walk})
			}
		}
	}

	if bestTo < 0 {
		return nil
	}
	return n.journey(from, bestRide, bestFrom, bestTo, bestWalk, depart, best, days)
}

// link returns the change between two stops (which must be linked).
func (n *Network) link(a, b int32) Change {
	i, _ := slices.BinarySearchFunc(n.changes[a], b, func(c Change, v int32) int { return int(c.to - v) })
	return n.changes[a][i]
}

func (n *Network) journey(from []int32, last *ride, at, dest, finalWalk int32, depart, arrive int64, days []day) *Journey {
	var rides []ride
	for r := last; r != nil; r = r.prev {
		rides = append(rides, *r)
	}
	slices.Reverse(rides)

	// Leave as late as possible: move each bus (last first) to the latest run
	// that still makes the next one, without changing the arrival time.
	var deadline int64
	for i := len(rides) - 1; i >= 0; i-- {
		r := &rides[i]
		p := &n.patterns[r.pattern]
		if i == len(rides)-1 {
			deadline = days[r.day].base + int64(p.trips[r.trip].arr[r.alight])
		} else {
			next := &rides[i+1]
			q := &n.patterns[next.pattern]
			deadline = days[next.day].base + int64(q.trips[next.trip].dep[next.board]) -
				int64(n.link(p.stops[r.alight], q.stops[next.board]).need)
		}
		t, d := r.trip, r.day
		for d < len(days) {
			if t++; t == len(p.trips) {
				t, d = -1, d+1
				continue
			}
			if days[d].base+int64(p.trips[t].arr[r.alight]) > deadline {
				break
			}
			if n.services[p.trips[t].Service].runs(days[d].num) {
				r.trip, r.day = t, d
			}
		}
	}

	j := &Journey{Arrive: arrive}
	walk := func(a, b int32, start int64, secs int32) {
		if a != b {
			j.Legs = append(j.Legs, Leg{Walk: true, From: a, To: b, Depart: start, Arrive: start + int64(secs)})
		}
	}
	// Where the traveller starts, and the walk to the first boarding stop.
	first := at
	if len(rides) > 0 {
		first = n.patterns[rides[0].pattern].stops[rides[0].board]
	}
	if len(rides) == 0 {
		walk(at, dest, depart, finalWalk)
		return j
	}
	if !slices.Contains(from, first) {
		origin, secs := int32(-1), int32(0)
		for _, s := range from {
			for _, c := range n.changes[s] {
				if c.to == first && (origin < 0 || c.walk < secs) {
					origin, secs = s, c.walk
				}
			}
		}
		r := rides[0]
		leaves := days[r.day].base + int64(n.patterns[r.pattern].trips[r.trip].dep[r.board])
		walk(origin, first, leaves-int64(secs), secs)
	}
	for i, r := range rides {
		p := &n.patterns[r.pattern]
		t := &p.trips[r.trip]
		a, b := p.stops[r.board], p.stops[r.alight]
		if i > 0 {
			prev := j.Legs[len(j.Legs)-1]
			walk(prev.To, a, prev.Arrive, n.link(prev.To, a).walk)
		}
		j.Legs = append(j.Legs, Leg{From: a, To: b, Route: t.Route, TripID: t.ID, Stops: int(r.alight - r.board),
			Depart: days[r.day].base + int64(t.dep[r.board]), Arrive: days[r.day].base + int64(t.arr[r.alight])})
	}
	end := j.Legs[len(j.Legs)-1]
	walk(end.To, dest, end.Arrive, finalWalk)
	return j
}

// Connected reports whether any chain of routes links the stops, ignoring times.
func (n *Network) Connected(from, to []int32) bool {
	seen := make([]bool, len(n.Stops))
	scanned := map[int32]int32{}
	var queue []int32
	add := func(s int32) {
		for _, c := range n.changes[s] {
			if !seen[c.to] {
				seen[c.to] = true
				queue = append(queue, c.to)
			}
		}
	}
	for _, s := range from {
		seen[s] = true
		queue = append(queue, s)
		add(s)
	}
	for len(queue) > 0 {
		s := queue[0]
		queue = queue[1:]
		for _, v := range n.visits[s] {
			p := &n.patterns[v.pattern]
			end, ok := scanned[v.pattern]
			if !ok {
				end = int32(len(p.stops))
			}
			if !p.pickup[v.pos] || v.pos >= end {
				continue
			}
			scanned[v.pattern] = v.pos
			for i := v.pos + 1; i < int32(len(p.stops)) && i <= end; i++ {
				if i < int32(len(p.stops)) && p.drop[i] {
					seen[p.stops[i]] = seen[p.stops[i]] || slices.Contains(to, p.stops[i])
					add(p.stops[i])
				}
			}
		}
	}
	for _, s := range to {
		if seen[s] {
			return true
		}
	}
	return false
}
