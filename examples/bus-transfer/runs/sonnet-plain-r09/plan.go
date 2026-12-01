package main

import (
	"math"
	"slices"
	"sort"
	"time"
)

// Leg is one bus ride or one walk. Times are seconds after midnight of the
// query date.
type Leg struct {
	Trip     *Trip // nil for a walk
	From, To int32
	Dep, Arr int
	Stops    int // stops travelled on the bus
}

// Journey is the answer to a query.
type Journey struct {
	Legs   []Leg
	Arrive int
}

// Failure says why there is no journey.
type Failure int

const (
	Found      Failure = iota
	NoService          // no bus runs at all in the search window
	NotLinked          // the timetable never connects the two places, on any day
	NoneInTime         // linked, but not from this time within the search window
)

// step records how a place was reached, so the journey can be rebuilt.
type step struct {
	prev     int32 // step that got us to the start of this one, -1 at the origin
	from, to int32
	dep, arr int
	trip     int32 // -1 for a walk
	stops    int32
}

// ready is a pending "from time at, one can board at stop having used n buses".
type ready struct {
	at      int
	stop    int32
	n, step int32
}

type queue []ready

func (q *queue) push(r ready) {
	h := append(*q, r)
	for i := len(h) - 1; i > 0; {
		p := (i - 1) / 2
		if h[p].at <= h[i].at {
			break
		}
		h[p], h[i] = h[i], h[p]
		i = p
	}
	*q = h
}

func (q *queue) pop() ready {
	h := *q
	top := h[0]
	h[0] = h[len(h)-1]
	h = h[:len(h)-1]
	for i := 0; ; {
		c := 2*i + 1
		if c >= len(h) {
			break
		}
		if c+1 < len(h) && h[c+1].at < h[c].at {
			c++
		}
		if h[i].at <= h[c].at {
			break
		}
		h[i], h[c] = h[c], h[i]
		i = c
	}
	*q = h
	return top
}

// onboard is the best known way of being on one run of a trip.
type onboard struct {
	n    int32 // buses used including this one; 0 means not reached
	prev int32
	pos  int32 // where we boarded
}

// day is one service day taking part in a search.
type day struct {
	offset int // seconds from the query date's midnight
	next   int // next connection to look at
	active []bool
	state  []onboard // per trip, allocated on first use
}

const none = math.MaxInt32

// Plan finds the journey from any of the origins to any of the targets that
// arrives earliest, leaving no sooner than depart (seconds after midnight of
// date) and arriving within horizon. Among equally early journeys it takes the
// one using the fewest buses.
//
// This is a Connection Scan: every hop of every bus is examined once, in
// departure order. It makes no assumption about the shape of the timetable.
func (n *Network) Plan(origins, targets []int32, date time.Time, depart int, horizon time.Duration) (*Journey, Failure) {
	isTarget := make([]bool, len(n.Stops))
	for _, t := range targets {
		isTarget[t] = true
	}
	for _, o := range origins {
		if isTarget[o] {
			return &Journey{Arrive: depart}, Found
		}
	}
	limit := depart + int(horizon/time.Second)

	var days []*day
	anyService := false
	first := -int(n.maxArr) / daySeconds
	for d := first; d*daySeconds <= limit; d++ {
		offset := d * daySeconds
		when := date.AddDate(0, 0, d)
		runs := make([]bool, len(n.Services))
		some := false
		for i := range n.Services {
			runs[i] = n.Services[i].runsOn(when)
			some = some || runs[i]
		}
		if !some {
			continue
		}
		start := sort.Search(len(n.conns), func(i int) bool { return int(n.conns[i].dep)+offset >= depart })
		if start == len(n.conns) {
			continue
		}
		days = append(days, &day{offset: offset, next: start, active: runs})
	}

	var (
		steps  []step
		wait   queue
		best   = make([]int32, len(n.Stops)) // fewest buses able to board here now
		via    = make([]int32, len(n.Stops)) // the step that achieved it
		arrive = limit + 1
		buses  = int32(none)
		final  = int32(-1)
	)
	for i := range best {
		best[i], via[i] = none, -1
	}
	reach := func(at int, count, s int32) {
		if at < arrive || (at == arrive && count < buses) {
			arrive, buses, final = at, count, s
		}
	}
	addStep := func(s step) int32 {
		steps = append(steps, s)
		return int32(len(steps) - 1)
	}

	for _, o := range origins {
		best[o] = 0
	}
	for _, o := range origins {
		for _, w := range n.walks[o] {
			at := depart + int(w.Seconds)
			s := addStep(step{prev: -1, from: o, to: w.To, dep: depart, arr: at, trip: -1})
			wait.push(ready{at, w.To, 0, s})
			if isTarget[w.To] && at <= limit {
				reach(at, 0, s)
			}
		}
	}

	for {
		// The next departure across all service days.
		var cur *day
		dep := math.MaxInt
		for _, d := range days {
			if d.next < len(n.conns) {
				if t := int(n.conns[d.next].dep) + d.offset; t < dep {
					cur, dep = d, t
				}
			}
		}
		// A bus leaving after the best arrival cannot improve on it.
		if cur == nil || dep > arrive || dep > limit {
			break
		}
		c := &n.conns[cur.next]
		cur.next++
		trip := &n.Trips[c.trip]
		if !cur.active[trip.Service] {
			continue
		}
		anyService = true
		for len(wait) > 0 && wait[0].at <= dep {
			r := wait.pop()
			if r.n < best[r.stop] {
				best[r.stop], via[r.stop] = r.n, r.step
			}
		}
		if cur.state == nil {
			cur.state = make([]onboard, len(n.Trips))
		}
		on := &cur.state[c.trip]
		if b := best[c.from]; b != none && !trip.Times[c.pos].NoBoard && (on.n == 0 || b+1 < on.n) {
			*on = onboard{n: b + 1, prev: via[c.from], pos: c.pos}
		}
		if on.n == 0 || trip.Times[c.pos+1].NoExit {
			continue
		}
		at := int(c.arr) + cur.offset
		if at > arrive || at > limit {
			continue
		}

		// Getting off here: note only what could still improve something.
		made := int32(-1)
		leg := func() int32 {
			if made < 0 {
				board := trip.Times[on.pos]
				made = addStep(step{
					prev: on.prev, from: board.Stop, to: c.to,
					dep: int(board.Dep) + cur.offset, arr: at,
					trip: c.trip, stops: c.pos + 1 - on.pos,
				})
			}
			return made
		}
		if isTarget[c.to] && (at < arrive || on.n < buses) {
			reach(at, on.n, leg())
		}
		if ch := n.change[c.to]; ch >= 0 && on.n < best[c.to] {
			wait.push(ready{at + int(ch), c.to, on.n, leg()})
		}
		for _, w := range n.walks[c.to] {
			to := at + int(w.Seconds)
			ending := isTarget[w.To] && to <= limit && (to < arrive || (to == arrive && on.n < buses))
			if !ending && on.n >= best[w.To] {
				continue
			}
			s := addStep(step{prev: leg(), from: c.to, to: w.To, dep: at, arr: to, trip: -1})
			wait.push(ready{to, w.To, on.n, s})
			if ending {
				reach(to, on.n, s)
			}
		}
	}

	if final < 0 {
		switch {
		case !n.linked(origins, isTarget):
			return nil, NotLinked
		case !anyService:
			return nil, NoService
		}
		return nil, NoneInTime
	}
	j := &Journey{Arrive: arrive}
	for s := final; s >= 0; s = steps[s].prev {
		st := steps[s]
		leg := Leg{From: st.from, To: st.to, Dep: st.dep, Arr: st.arr, Stops: int(st.stops)}
		if st.trip >= 0 {
			leg.Trip = &n.Trips[st.trip]
		}
		j.Legs = append(j.Legs, leg)
	}
	slices.Reverse(j.Legs)
	return j, Found
}

// linked reports whether some sequence of buses and walks leads from an origin
// to a target when times and service days are ignored.
func (n *Network) linked(origins []int32, isTarget []bool) bool {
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
			if isTarget[w.To] {
				return true
			}
			visit(w.To)
		}
	}
	scanned := make([]int32, len(n.Trips)) // earliest position already followed
	for i := range scanned {
		scanned[i] = none
	}
	for len(todo) > 0 {
		s := todo[len(todo)-1]
		todo = todo[:len(todo)-1]
		for _, b := range n.boardings[s] {
			times := n.Trips[b.trip].Times
			end := min(scanned[b.trip], int32(len(times)-1))
			if b.pos >= end {
				continue
			}
			scanned[b.trip] = b.pos
			for p := b.pos + 1; p <= end; p++ {
				if times[p].NoExit {
					continue
				}
				at := times[p].Stop
				if isTarget[at] {
					return true
				}
				if n.change[at] >= 0 {
					visit(at)
				}
				for _, w := range n.walks[at] {
					if isTarget[w.To] {
						return true
					}
					visit(w.To)
				}
			}
		}
	}
	return false
}
