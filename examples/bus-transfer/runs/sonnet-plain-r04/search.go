package main

// Earliest-arrival search (RAPTOR: round k finds the best arrivals using k buses).

import (
	"errors"
	"math"
	"slices"
	"time"
)

const never = int64(math.MaxInt64)

type Leg struct {
	Walk            bool
	From, To        int32
	Depart, Arrive  time.Time
	Route, Headsign string
}

type Journey struct {
	Depart, Arrive time.Time
	Legs           []Leg
}

func (j *Journey) Buses() (c int) {
	for _, l := range j.Legs {
		if !l.Walk {
			c++
		}
	}
	return
}

type Query struct {
	From, To  []int32   // any of these stops will do
	At        time.Time // wall-clock date and time in the network's time zone
	DaysAhead int       // how many days after the start date to keep looking
}

// NoJourney explains why nothing was found.
type NoJourney struct{ Reason string }

func (e *NoJourney) Error() string { return "No journey possible: " + e.Reason }

type serviceDay struct {
	base   int64  // unix time that timetable second 0 refers to
	active []bool // per service
}

// days lists the service days that can matter, including earlier ones whose
// trips run past midnight.
func (n *Network) days(at time.Time, ahead int) []serviceDay {
	back := int(n.maxTime / 86400)
	var out []serviceDay
	for k := -back; k <= ahead; k++ {
		noon := time.Date(at.Year(), at.Month(), at.Day()+k, 12, 0, 0, 0, n.loc)
		d := serviceDay{base: noon.Unix() - 12*3600, active: make([]bool, len(n.services))}
		for i := range n.services {
			d.active[i] = n.services[i].runs(noon)
		}
		out = append(out, d)
	}
	return out
}

// label records how a stop was reached, so the journey can be rebuilt.
type label struct {
	prev          *label // the label we boarded or walked from; nil at the origin
	from, to      int32
	depart, reach int64
	pattern, trip int32 // pattern < 0 means walking
}

type searcher struct {
	n        *Network
	days     []serviceDay
	from     []int32
	egress   map[int32]walk // stop -> walk (seconds) to which destination stop
	maxBuses int
}

// run returns the final label of the earliest arrival leaving at or after start.
// Among equal arrivals it keeps the one using the fewest buses.
func (s *searcher) run(start int64) (*label, int64) {
	n := s.n
	size := len(n.Stops)
	ready := make([]int64, size)    // earliest time we can board here
	how := make([]*label, size)     // label that gave ready
	arrived := make([]int64, size)  // earliest arrival here by bus
	byBus := make([]*label, size)   // label that gave arrived
	isMarked := make([]bool, size)  // ready improved in the last round
	isReached := make([]bool, size) // arrived improved in this round
	for i := range ready {
		ready[i], arrived[i] = never, never
	}
	var marked, reached []int32
	var best *label
	bestAt := never

	setReady := func(stop int32, t int64, l *label) {
		if t >= ready[stop] {
			return
		}
		ready[stop], how[stop] = t, l
		if !isMarked[stop] {
			isMarked[stop] = true
			marked = append(marked, stop)
		}
	}
	for _, f := range s.from {
		setReady(f, start, nil)
	}
	for _, f := range s.from {
		for _, w := range n.walks[f] {
			t := start + int64(w.secs)
			l := &label{from: f, to: w.to, depart: start, reach: t, pattern: -1}
			setReady(w.to, t, l)
		}
	}
	// Walking only: a single direct link (walks are never chained).
	for stop, e := range s.egress {
		if l := how[stop]; e.to == stop && l != nil {
			if t := ready[stop]; t < bestAt || (t == bestAt && stop < best.to) {
				best, bestAt = l, t
			}
		}
	}

	earliest := make([]int32, len(n.patterns)) // first position to scan from
	for i := range earliest {
		earliest[i] = -1
	}
	var queue []int32

	for round := 0; len(marked) > 0 && (s.maxBuses <= 0 || round < s.maxBuses); round++ {
		queue = queue[:0]
		for _, stop := range marked {
			isMarked[stop] = false
			for _, r := range n.serving[stop] {
				if e := earliest[r.pattern]; e < 0 {
					earliest[r.pattern] = r.pos
					queue = append(queue, r.pattern)
				} else if r.pos < e {
					earliest[r.pattern] = r.pos
				}
			}
		}
		marked = marked[:0]
		slices.Sort(queue) // deterministic results

		// Ride: ready/how are only changed after all patterns are scanned.
		reached = reached[:0]
		for _, pi := range queue {
			p := &n.patterns[pi]
			from := int(earliest[pi])
			earliest[pi] = -1
			width := len(p.stops)
			for di := range s.days {
				day := &s.days[di]
				cur, boardPos := len(p.trips), -1
				for pos := from; pos < width; pos++ {
					stop := p.stops[pos]
					if boardPos >= 0 && p.flags[pos]&noExit == 0 {
						t := day.base + int64(p.times[cur*width+pos].arr)
						if t < arrived[stop] && t < bestAt {
							arrived[stop] = t
							l := &label{prev: how[p.stops[boardPos]], from: p.stops[boardPos], to: stop,
								depart: day.base + int64(p.times[cur*width+boardPos].dep), reach: t,
								pattern: pi, trip: int32(cur)}
							byBus[stop] = l
							if !isReached[stop] {
								isReached[stop] = true
								reached = append(reached, stop)
							}
							if e, ok := s.egress[stop]; ok {
								total := t + int64(e.secs)
								if total < bestAt {
									bestAt, best = total, l
									if e.to != stop {
										best = &label{prev: l, from: stop, to: e.to, depart: t, reach: total, pattern: -1}
									}
								}
							}
						}
					}
					// Can an earlier trip be caught here?
					at := ready[stop]
					if at == never || p.flags[pos]&noBoard != 0 {
						continue
					}
					rel := at - day.base
					if cur < len(p.trips) && int64(p.times[cur*width+pos].dep) < rel {
						continue
					}
					lo, hi := 0, cur
					for lo < hi {
						m := (lo + hi) / 2
						if int64(p.times[m*width+pos].dep) >= rel {
							hi = m
						} else {
							lo = m + 1
						}
					}
					for lo < cur && p.trips[lo].service >= 0 && !day.active[p.trips[lo].service] {
						lo++
					}
					if lo < cur {
						cur, boardPos = lo, pos
					}
				}
			}
		}

		// Change: wait at the same stop, or walk to another one.
		for _, stop := range reached {
			isReached[stop] = false
			l, t := byBus[stop], arrived[stop]
			if c := n.change[stop]; c >= 0 {
				setReady(stop, t+int64(c), l)
			}
			for _, w := range n.walks[stop] {
				d := int64(max(int(w.secs), n.opt.MinChange))
				if t+d < ready[w.to] {
					setReady(w.to, t+d, &label{prev: l, from: stop, to: w.to,
						depart: t, reach: t + int64(w.secs), pattern: -1})
				}
			}
		}
	}
	return best, bestAt
}

func (s *searcher) journey(end *label) *Journey {
	n := s.n
	j := &Journey{}
	for l := end; l != nil; l = l.prev {
		leg := Leg{From: l.from, To: l.to, Walk: l.pattern < 0,
			Depart: time.Unix(l.depart, 0).In(n.loc), Arrive: time.Unix(l.reach, 0).In(n.loc)}
		if !leg.Walk {
			t := n.patterns[l.pattern].trips[l.trip]
			leg.Route, leg.Headsign = t.route, t.headsign
		}
		j.Legs = append(j.Legs, leg)
	}
	slices.Reverse(j.Legs)
	// Leave for the first bus only when needed.
	if len(j.Legs) > 1 && j.Legs[0].Walk {
		w := &j.Legs[0]
		d := w.Arrive.Sub(w.Depart)
		w.Arrive = j.Legs[1].Depart
		w.Depart = w.Arrive.Add(-d)
	}
	j.Depart, j.Arrive = j.Legs[0].Depart, j.Legs[len(j.Legs)-1].Arrive
	return j
}

// Plan finds the journey that arrives earliest. Among those it takes the fewest
// buses, then leaves as late as possible.
func (n *Network) Plan(q Query) (*Journey, error) {
	if len(q.From) == 0 || len(q.To) == 0 {
		return nil, errors.New("start and destination are required")
	}
	for _, f := range q.From {
		if slices.Contains(q.To, f) {
			return nil, &NoJourney{"the start and the destination are the same place, so no bus is needed."}
		}
	}
	// Re-read the wall-clock time in the network's zone.
	a := q.At
	start := time.Date(a.Year(), a.Month(), a.Day(), a.Hour(), a.Minute(), a.Second(), 0, n.loc)
	s := &searcher{n: n, days: n.days(start, max(q.DaysAhead, 0)), from: q.From, egress: map[int32]walk{}}

	for _, t := range q.To {
		s.egress[t] = walk{to: t}
	}
	// Stops from which one can walk to the destination.
	isTarget := map[int32]bool{}
	for _, t := range q.To {
		isTarget[t] = true
	}
	for i := range n.walks {
		for _, w := range n.walks[i] {
			if e, ok := s.egress[int32(i)]; isTarget[w.to] && (!ok || w.secs < e.secs) {
				s.egress[int32(i)] = walk{to: w.to, secs: w.secs}
			}
		}
	}

	from := start.Unix()
	end, arrive := s.run(from)
	if end == nil {
		return nil, n.explain(s, q, start)
	}
	best := s.journey(end)

	// Same arrival, no more buses, but leaving as late as possible. Leaving
	// later never gets you there earlier, so a binary search is exact.
	s.maxBuses = best.Buses()
	if s.maxBuses > 0 {
		lo, hi := from, arrive
		for lo < hi {
			mid := lo + (hi-lo+1)/2
			if e, t := s.run(mid); e != nil && t <= arrive {
				lo = mid
			} else {
				hi = mid - 1
			}
		}
		if e, t := s.run(lo); e != nil && t <= arrive {
			best = s.journey(e)
		}
	}
	return best, nil
}

// explain works out why the search failed.
func (n *Network) explain(s *searcher, q Query, start time.Time) error {
	served := func(stops []int32, boarding bool) bool {
		for _, x := range stops {
			for _, r := range n.serving[x] {
				p := &n.patterns[r.pattern]
				last := int(r.pos) == len(p.stops)-1
				if boarding && !last && p.flags[r.pos]&noBoard == 0 {
					return true
				}
				if !boarding && r.pos > 0 && p.flags[r.pos]&noExit == 0 {
					return true
				}
			}
		}
		return false
	}
	var nearFrom, nearTo []int32
	nearFrom = append(nearFrom, q.From...)
	for _, f := range q.From {
		for _, w := range n.walks[f] {
			nearFrom = append(nearFrom, w.to)
		}
	}
	for x := range s.egress {
		nearTo = append(nearTo, x)
	}
	if !served(nearFrom, true) {
		return &NoJourney{"no bus ever leaves from the start stop."}
	}
	if !served(nearTo, false) {
		return &NoJourney{"no bus ever arrives at the destination stop."}
	}
	if !n.connected(nearFrom, s.egress) {
		return &NoJourney{"no combination of routes links these two stops, at any time of day."}
	}
	if n.hasCalendar {
		any := false
		for _, d := range s.days {
			any = any || slices.Contains(d.active, true)
		}
		if !any {
			return &NoJourney{"the timetable has no service at all around " + start.Format("2006-01-02") +
				" (is the date inside the period the feed covers?)."}
		}
	}
	last := start.AddDate(0, 0, max(q.DaysAhead, 0))
	return &NoJourney{"no connection leaving after " + start.Format("15:04 on Mon 2006-01-02") +
		" gets there with services up to " + last.Format("Mon 2006-01-02") + "."}
}

// connected reports whether the routes link the stops, ignoring all times.
func (n *Network) connected(from []int32, to map[int32]walk) bool {
	seen := make([]bool, len(n.Stops))
	scanned := make([]int, len(n.patterns)) // boarding positions >= this are done
	for i := range scanned {
		scanned[i] = math.MaxInt
	}
	var todo []int32
	add := func(s int32) {
		if !seen[s] {
			seen[s] = true
			todo = append(todo, s)
		}
	}
	for _, f := range from {
		add(f)
	}
	for len(todo) > 0 {
		x := todo[len(todo)-1]
		todo = todo[:len(todo)-1]
		if _, ok := to[x]; ok {
			return true
		}
		for _, w := range n.walks[x] {
			add(w.to)
		}
		for _, r := range n.serving[x] {
			p := &n.patterns[r.pattern]
			if p.flags[r.pos]&noBoard != 0 || int(r.pos) >= scanned[r.pattern] {
				continue
			}
			for i := int(r.pos) + 1; i < len(p.stops) && i <= scanned[r.pattern]; i++ {
				if p.flags[i]&noExit == 0 {
					add(p.stops[i])
				}
			}
			scanned[r.pattern] = int(r.pos)
		}
	}
	return false
}
