package planner

import (
	"errors"
	"fmt"
	"sort"
)

const inf = int32(1<<31 - 1)

type labelKind uint8

const (
	kindOrigin labelKind = iota
	kindRide
	kindWalk
)

// label is an immutable record of how a stop was reached. Labels link back to
// the origin through prev, which is how the journey is reconstructed.
type label struct {
	prev   int32
	kind   labelKind
	trip   int32
	day    int32 // ride: service day offset from the query date
	from   int32
	to     int32
	depAbs int32 // seconds after query-date midnight
	arrAbs int32
}

// entry records that a trip (on one service day) has been boarded.
type entry struct {
	stamp     uint32
	prev      int32 // label that made the boarding stop ready
	boardStop int32
	boardAbs  int32
}

// Searcher answers earliest-arrival queries. It reuses its buffers between
// queries, so keep one Searcher per goroutine.
type Searcher struct {
	net      *Network
	arr      []int32 // earliest arrival at each stop, by any means
	ready    []int32 // earliest time a bus can be boarded at each stop
	arrLbl   []int32
	readyLbl []int32
	labels   []label
	entries  []entry
	gen      uint32
}

// NewSearcher returns a Searcher for n.
func NewSearcher(n *Network) *Searcher { return &Searcher{net: n} }

// Query asks for the journey that reaches To as early as possible, leaving From
// no earlier than Depart on Date.
type Query struct {
	From, To  int32
	Date      Day
	Depart    int32 // seconds after midnight of Date
	MinChange int32 // seconds needed to change buses (at least 1)
	DaysAhead int   // how many further service days may be used
}

type cursor struct {
	pos int // index into the time-sorted connection list
	k   int32
	act []bool
}

func lowerBoundDep(conns []Conn, tod int32) int {
	return sort.Search(len(conns), func(i int) bool { return conns[i].Dep >= tod })
}

// Earliest finds the earliest-arriving journey (Connection Scan Algorithm).
//
// Connections are scanned in departure-time order across the query date and the
// following DaysAhead service days. A trip is boarded at the first connection
// whose departure stop is ready in time; a stop is "ready" once a bus has been
// left and MinChange has passed, or immediately for the origin. Walking links
// are applied after every alighting, so a walk also needs MinChange.
//
// The result is exact for the timetable: no earlier arrival exists under these
// rules. Journeys are not optimised for fewest changes among equal arrivals.
func (s *Searcher) Earliest(q Query) (Result, error) {
	n := s.net
	nst := len(n.Stops)
	switch {
	case q.From < 0 || int(q.From) >= nst || q.To < 0 || int(q.To) >= nst:
		return Result{}, errors.New("stop out of range")
	case q.DaysAhead < 0:
		return Result{}, errors.New("DaysAhead must be >= 0")
	case q.MinChange < 1:
		return Result{}, errors.New("MinChange must be at least 1 second")
	case q.Depart < 0:
		return Result{}, errors.New("departure time must be >= 0")
	}
	res := Result{Date: q.Date, Depart: q.Depart, From: n.Stops[q.From].Name, To: n.Stops[q.To].Name}
	if q.From == q.To {
		res.Found = true
		res.Arrive = q.Depart
		return res, nil
	}

	nTrips := int32(len(n.trips))
	slots := q.DaysAhead + 2 // service days -1 .. DaysAhead
	s.prepare(nst, slots*len(n.trips))

	T := q.Depart
	origin := s.push(label{prev: -1, kind: kindOrigin, from: q.From, to: q.From, depAbs: T, arrAbs: T})
	s.arr[q.From], s.arrLbl[q.From] = T, origin
	s.ready[q.From], s.readyLbl[q.From] = T, origin
	for _, f := range n.foot[q.From] {
		at := T + f.Dur
		if at < s.arr[f.To] || at < s.ready[f.To] {
			w := s.push(label{prev: origin, kind: kindWalk, from: q.From, to: f.To, depAbs: T, arrAbs: at})
			if at < s.arr[f.To] {
				s.arr[f.To], s.arrLbl[f.To] = at, w
			}
			if at < s.ready[f.To] {
				s.ready[f.To], s.readyLbl[f.To] = at, w
			}
		}
	}

	curs := make([]cursor, slots)
	for slot := range curs {
		k := int32(slot - 1)
		curs[slot] = cursor{
			k:   k,
			act: n.activeTrips(q.Date + Day(k)),
			pos: lowerBoundDep(n.conns, T-k*secondsPerDay),
		}
	}

	boarded := 0
	for {
		// Pick the next connection (earliest departure) over all service days.
		best := -1
		bestAbs := inf
		for ci := range curs {
			c := &curs[ci]
			for c.pos < len(n.conns) {
				cn := &n.conns[c.pos]
				if cn.Dep >= maxTod {
					c.pos = len(n.conns)
					break
				}
				if c.act[cn.Trip] {
					break
				}
				c.pos++ // trip does not run on this service day
			}
			if c.pos < len(n.conns) {
				if abs := c.k*secondsPerDay + n.conns[c.pos].Dep; abs < bestAbs {
					bestAbs, best = abs, ci
				}
			}
		}
		// Nothing later can improve on the destination's current arrival.
		if best < 0 || bestAbs >= s.arr[q.To] {
			break
		}

		c := &curs[best]
		cn := n.conns[c.pos]
		c.pos++
		e := &s.entries[int32(best)*nTrips+cn.Trip]
		if e.stamp != s.gen {
			// Not on board yet: try to board here.
			if cn.Flags&flagBoard == 0 || s.ready[cn.From] > bestAbs {
				continue
			}
			*e = entry{stamp: s.gen, prev: s.readyLbl[cn.From], boardStop: cn.From, boardAbs: bestAbs}
			boarded++
		}
		if cn.Flags&flagAlight == 0 {
			continue
		}
		s.alight(e, cn.Trip, c.k, cn.To, c.k*secondsPerDay+cn.Arr, q.MinChange)
	}

	dest := q.To
	if s.arr[dest] == inf {
		res.Reason = s.explain(q, boarded)
		return res, nil
	}
	res.Found = true
	res.Arrive = s.arr[dest]

	// Walk the label chain back to the origin, then reverse it.
	var chain []label
	for l := s.arrLbl[dest]; l >= 0; l = s.labels[l].prev {
		if s.labels[l].kind != kindOrigin {
			chain = append(chain, s.labels[l])
		}
	}
	rides := 0
	for i := len(chain) - 1; i >= 0; i-- {
		lb := chain[i]
		leg := Leg{
			From:   n.Stops[lb.from].Name,
			To:     n.Stops[lb.to].Name,
			FromID: n.Stops[lb.from].ID,
			ToID:   n.Stops[lb.to].ID,
			Depart: lb.depAbs,
			Arrive: lb.arrAbs,
		}
		if lb.kind == kindRide {
			rides++
			ti := n.trips[lb.trip]
			leg.Mode = "bus"
			leg.Route = n.Routes[ti.Route]
			leg.Trip = ti.ID
			leg.Headsign = ti.Headsign
			leg.ServiceDate = q.Date + Day(lb.day)
		} else {
			leg.Mode = "walk"
		}
		res.Legs = append(res.Legs, leg)
	}
	if rides > 1 {
		res.Changes = rides - 1
	}
	return res, nil
}

// alight records the arrival of a trip at stop to, and relaxes the footpaths from it.
func (s *Searcher) alight(e *entry, trip, day, to, arrAbs, mc int32) {
	readyT := arrAbs + mc
	lbl := int32(-1)
	if arrAbs < s.arr[to] || readyT < s.ready[to] {
		lbl = s.push(label{prev: e.prev, kind: kindRide, trip: trip, day: day, from: e.boardStop, to: to, depAbs: e.boardAbs, arrAbs: arrAbs})
		if arrAbs < s.arr[to] {
			s.arr[to], s.arrLbl[to] = arrAbs, lbl
		}
		if readyT < s.ready[to] {
			s.ready[to], s.readyLbl[to] = readyT, lbl
		}
	}
	for _, f := range s.net.foot[to] {
		at := arrAbs + f.Dur
		rt := readyT + f.Dur
		if at >= s.arr[f.To] && rt >= s.ready[f.To] {
			continue
		}
		if lbl < 0 {
			lbl = s.push(label{prev: e.prev, kind: kindRide, trip: trip, day: day, from: e.boardStop, to: to, depAbs: e.boardAbs, arrAbs: arrAbs})
		}
		w := s.push(label{prev: lbl, kind: kindWalk, from: to, to: f.To, depAbs: arrAbs, arrAbs: at})
		if at < s.arr[f.To] {
			s.arr[f.To], s.arrLbl[f.To] = at, w
		}
		if rt < s.ready[f.To] {
			s.ready[f.To], s.readyLbl[f.To] = rt, w
		}
	}
}

// explain says why no journey was found, distinguishing the three usual causes.
func (s *Searcher) explain(q Query, boarded int) string {
	n := s.net
	from, to := n.Stops[q.From].Name, n.Stops[q.To].Name
	when := fmt.Sprintf("%s at or after %s", DayString(q.Date), Clock(q.Depart))
	window := "the query date only"
	if q.DaysAhead == 1 {
		window = "the query date or the next service day"
	} else if q.DaysAhead > 1 {
		window = fmt.Sprintf("the query date or any of the %d following service days", q.DaysAhead)
	}
	switch {
	case n.comp[q.From] != n.comp[q.To]:
		return fmt.Sprintf("No journey: no chain of bus lines or walks links %q and %q, so they cannot be reached from one another whatever the timetable.", from, to)
	case !n.used[q.From]:
		return fmt.Sprintf("No journey: no bus serves %q.", from)
	case boarded == 0:
		return fmt.Sprintf("No journey: no bus can be caught from %q (or from a stop within walking distance) %s, on %s.", from, when, window)
	default:
		return fmt.Sprintf("No journey: the network connects %q and %q, but no sequence of buses (allowing %s to change) reaches %q leaving %s, on %s.",
			from, to, minChangeText(q.MinChange), to, when, window)
	}
}

func minChangeText(sec int32) string {
	if sec%60 == 0 {
		return fmt.Sprintf("%d min", sec/60)
	}
	return fmt.Sprintf("%d s", sec)
}

func (s *Searcher) prepare(nst, nEntries int) {
	if len(s.arr) != nst {
		s.arr = make([]int32, nst)
		s.ready = make([]int32, nst)
		s.arrLbl = make([]int32, nst)
		s.readyLbl = make([]int32, nst)
	}
	for i := 0; i < nst; i++ {
		s.arr[i], s.ready[i] = inf, inf
		s.arrLbl[i], s.readyLbl[i] = -1, -1
	}
	if len(s.entries) < nEntries {
		s.entries = make([]entry, nEntries)
	}
	s.labels = s.labels[:0]
	s.gen++
	if s.gen == 0 { // wrapped around: clear stamps
		for i := range s.entries {
			s.entries[i].stamp = 0
		}
		s.gen = 1
	}
}

func (s *Searcher) push(l label) int32 {
	s.labels = append(s.labels, l)
	return int32(len(s.labels) - 1)
}
