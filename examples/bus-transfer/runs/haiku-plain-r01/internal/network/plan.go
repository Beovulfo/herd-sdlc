package network

import (
	"fmt"
	"math"
	"sort"
	"time"
)

// Query asks for the earliest arrival from any origin stop to any destination
// stop, departing no earlier than Depart on Date.
type Query struct {
	From, To  []int32
	Date      time.Time
	Depart    int32 // seconds after midnight of Date; may be >= DaySecs
	MinChange int32 // seconds needed to change vehicles (boarding buffer)
}

// LegKind tells a walking leg from a bus leg.
type LegKind int

const (
	Ride LegKind = iota
	Walk
)

// Leg is one part of a journey: a bus ride or a walk between stops.
type Leg struct {
	Kind     LegKind
	TripID   string // rides only
	Route    string // rides only
	From, To int32
	Dep, Arr int32
}

// Journey is a complete itinerary.
type Journey struct {
	Legs   []Leg
	Depart int32 // departure of the first leg
	Arrive int32
}

// Result is either a journey or the reason none exists.
type Result struct {
	Journey *Journey
	Reason  string
}

const (
	labelStart uint8 = iota
	labelWalk
	labelRide
)

// label is an immutable record of how a state was reached. Labels form a
// chain through prev, which makes reconstruction independent of later updates.
type label struct {
	kind     uint8
	from, to int32 // walk: from/to stop; ride: boarding/alighting stop
	trip     int32 // ride only
	t0, t1   int32 // walk: start/end; ride: boarding dep / alighting arr
	prev     int32
}

const inf = math.MaxInt32

// searcher holds the scratch state of one Connection Scan run.
type searcher struct {
	n      *Network
	margin int32
	isTo   []bool

	// readyT[s]: earliest time one can board a bus at s (after any transfer
	// buffer); readyL[s]: the label that achieved it.
	readyT []int32
	readyL []int32

	// Per trip instance (trip*2 + day). day 0 = service day of the query,
	// day 1 = service day before it (its times are shifted by -DaySecs).
	// boardPrev < 0 means the trip has not been boarded yet.
	boardPrev []int32
	boardStop []int32
	boardDep  []int32

	labels []label
	best   int32
	bestL  int32
}

// Plan returns the journey that arrives earliest, or the reason none exists.
func (n *Network) Plan(q Query) Result {
	if len(q.From) == 0 || len(q.To) == 0 {
		return Result{Reason: "no origin or destination stop given"}
	}
	if q.MinChange < 1 {
		// A zero buffer could make a bus connection depend on connection
		// order within the same second; one second keeps the scan exact.
		q.MinChange = 1
	}
	if j := n.search(q); j != nil {
		return Result{Journey: j}
	}
	return Result{Reason: n.explain(q)}
}

func (n *Network) search(q Query) *Journey {
	ns := len(n.Stops)
	nt := len(n.Trips)
	s := &searcher{
		n:         n,
		margin:    q.MinChange,
		isTo:      make([]bool, ns),
		readyT:    make([]int32, ns),
		readyL:    make([]int32, ns),
		boardPrev: make([]int32, 2*nt),
		boardStop: make([]int32, 2*nt),
		boardDep:  make([]int32, 2*nt),
		best:      inf,
		bestL:     -1,
	}
	for i := range s.readyT {
		s.readyT[i] = inf
		s.readyL[i] = -1
	}
	for i := range s.boardPrev {
		s.boardPrev[i] = -1
	}
	for _, t := range q.To {
		s.isTo[t] = true
	}
	svcToday := make([]bool, len(n.Services))
	svcYest := make([]bool, len(n.Services))
	yesterday := q.Date.AddDate(0, 0, -1)
	for i := range n.Services {
		svcToday[i] = n.Services[i].RunsOn(q.Date)
		svcYest[i] = n.Services[i].RunsOn(yesterday)
	}

	dep := q.Depart
	s.labels = append(s.labels, label{kind: labelStart, t0: dep, t1: dep, prev: -1})

	// Origins: ready at their own time, or after a walk (no buffer needed
	// before the first bus).
	for _, f := range q.From {
		if s.isTo[f] {
			s.offer(dep, 0)
		}
		s.offerReady(f, dep, func() int32 { return 0 })
		to, secs := n.Walk(f)
		for k, u := range to {
			d := secs[k]
			if s.isTo[u] {
				s.offer(dep+d, s.addLabelWalkFrom(0, f, u, dep, dep+d))
			}
			s.offerReady(u, dep+d, func() int32 {
				return s.addLabelWalkFrom(0, f, u, dep, dep+d)
			})
		}
	}

	// Connection Scan: the scan merges two sorted streams of hops, one for
	// the query's service day and one for the day before (shifted to the
	// query's clock). Hops are visited in departure order.
	conns := n.conns
	iA := lowerBound(conns, dep)
	iB := lowerBound(conns, dep+DaySecs)
	for {
		for iA < len(conns) && !svcToday[conns[iA].svc] {
			iA++
		}
		for iB < len(conns) && !svcYest[conns[iB].svc] {
			iB++
		}
		var c conn
		var day int32
		switch {
		case iA < len(conns) && (iB >= len(conns) || conns[iA].dep <= conns[iB].dep-DaySecs):
			c, day = conns[iA], 0
			iA++
		case iB < len(conns):
			c, day = conns[iB], 1
			iB++
		default:
			return s.result(q)
		}
		off := day * DaySecs
		d := c.dep - off
		if d >= s.best {
			// Hops are sorted by departure, and every later hop departs at or
			// after d, so none can improve the best arrival.
			return s.result(q)
		}
		ti := c.trip*2 + day
		if s.boardPrev[ti] < 0 {
			if s.readyT[c.from] > d {
				continue
			}
			s.boardPrev[ti] = s.readyL[c.from]
			s.boardStop[ti] = c.from
			s.boardDep[ti] = d
		}
		s.alight(ti, c.to, c.arr-off)
	}
}

// alight handles a vehicle arriving at stop at time a on trip instance ti.
func (s *searcher) alight(ti, stop, a int32) {
	n := s.n
	ride := int32(-1)
	ensureRide := func() int32 {
		if ride < 0 {
			ride = s.addLabel(label{
				kind: labelRide, from: s.boardStop[ti], to: stop, trip: ti / 2,
				t0: s.boardDep[ti], t1: a, prev: s.boardPrev[ti],
			})
		}
		return ride
	}

	// Arriving by bus here means the next bus needs the transfer buffer.
	if s.isTo[stop] {
		s.offer(a, ensureRide())
	}
	s.offerReady(stop, a+s.margin, ensureRide)

	to, secs := n.Walk(stop)
	for k, u := range to {
		d := secs[k]
		if s.isTo[u] {
			s.offer(a+d, s.addLabelWalkFrom(ensureRide(), stop, u, a, a+d))
		}
		s.offerReady(u, a+d+s.margin, func() int32 {
			return s.addLabelWalkFrom(ensureRide(), stop, u, a, a+d)
		})
	}
}

// offerReady offers a boarding-ready time t at stop. The label is created by
// mk only when the offer improves the stop, so the label array stays small.
func (s *searcher) offerReady(stop, t int32, mk func() int32) {
	if t < s.readyT[stop] {
		s.readyT[stop] = t
		s.readyL[stop] = mk()
	}
}

// offer records an arrival at a destination stop with the given label.
func (s *searcher) offer(t int32, lbl int32) {
	if t < s.best {
		s.best = t
		s.bestL = lbl
	}
}

func (s *searcher) addLabel(l label) int32 {
	s.labels = append(s.labels, l)
	return int32(len(s.labels) - 1)
}

// addLabelWalkFrom creates a walk label after the ride that ended at from. It
// is used when a walk candidate is actually accepted.
func (s *searcher) addLabelWalkFrom(prev int32, from, to, t0, t1 int32) int32 {
	return s.addLabel(label{kind: labelWalk, from: from, to: to, t0: t0, t1: t1, prev: prev})
}

// result reconstructs the best journey found so far.
func (s *searcher) result(q Query) *Journey {
	if s.best == inf {
		return nil
	}
	var legs []Leg
	for i := s.bestL; i >= 0 && s.labels[i].kind != labelStart; i = s.labels[i].prev {
		l := s.labels[i]
		switch l.kind {
		case labelRide:
			t := &s.n.Trips[l.trip]
			legs = append(legs, Leg{Kind: Ride, TripID: t.ID, Route: t.Route,
				From: l.from, To: l.to, Dep: l.t0, Arr: l.t1})
		case labelWalk:
			legs = append(legs, Leg{Kind: Walk, From: l.from, To: l.to, Dep: l.t0, Arr: l.t1})
		}
	}
	for i, j := 0, len(legs)-1; i < j; i, j = i+1, j-1 {
		legs[i], legs[j] = legs[j], legs[i]
	}
	depart := q.Depart
	if len(legs) > 0 {
		depart = legs[0].Dep
	}
	return &Journey{Legs: legs, Depart: depart, Arrive: s.best}
}

func lowerBound(conns []conn, dep int32) int {
	return sort.Search(len(conns), func(i int) bool { return conns[i].dep >= dep })
}

// explain says why no journey exists, in order of the checks a person would
// make: no service at all on the day, no bus connection at all, or a
// connection that cannot be caught in time.
func (n *Network) explain(q Query) string {
	date := q.Date.Format("2006-01-02")
	depart := clock(q.Depart)
	origin := n.stopNames(q.From)
	dest := n.stopNames(q.To)

	// Stop-to-stop reachability on this date, ignoring the clock.
	ns := len(n.Stops)
	adj := make([][]int32, ns)
	yesterday := q.Date.AddDate(0, 0, -1)
	actToday := make([]bool, len(n.Services))
	actYest := make([]bool, len(n.Services))
	for i := range n.Services {
		actToday[i] = n.Services[i].RunsOn(q.Date)
		actYest[i] = n.Services[i].RunsOn(yesterday)
	}
	anyService := false
	for _, c := range n.conns {
		// Yesterday's services only count once they run past midnight of the
		// query date; their earlier hops are not on this date at all.
		if actToday[c.svc] || (actYest[c.svc] && c.dep >= DaySecs) {
			adj[c.from] = append(adj[c.from], c.to)
			anyService = true
		}
	}
	if !anyService {
		return fmt.Sprintf("No journey: no bus runs at all on %s.", date)
	}
	seen := make([]bool, ns)
	var queue []int32
	for _, f := range q.From {
		if !seen[f] {
			seen[f] = true
			queue = append(queue, f)
		}
	}
	reach := func(stop int32) {
		to, _ := n.Walk(stop)
		for _, u := range to {
			if !seen[u] {
				seen[u] = true
				queue = append(queue, u)
			}
		}
	}
	for _, f := range q.From {
		reach(f)
	}
	for len(queue) > 0 {
		v := queue[len(queue)-1]
		queue = queue[:len(queue)-1]
		for _, u := range adj[v] {
			if !seen[u] {
				seen[u] = true
				queue = append(queue, u)
				reach(u)
			}
		}
	}
	connected := false
	for _, t := range q.To {
		if seen[t] {
			connected = true
			break
		}
	}
	if !connected {
		served := false
		for _, f := range q.From {
			if len(adj[f]) > 0 {
				served = true
				break
			}
		}
		if !served {
			return fmt.Sprintf("No journey: no bus serves %s on %s.", origin, date)
		}
		return fmt.Sprintf("No journey: no bus route connects %s with %s on %s (even ignoring times).",
			origin, dest, date)
	}

	// Connected on this date, but no feasible departure at or after the clock
	// time. Find the earliest journey of the day to say when service exists.
	early := q
	early.Depart = 0
	if j := n.search(early); j != nil {
		return fmt.Sprintf("No journey: %s and %s are connected on %s, but no bus can be caught "+
			"departing at or after %s (with a %s minimum change time). The earliest journey of "+
			"that day leaves at %s and arrives at %s.",
			origin, dest, date, depart, durationText(q.MinChange), clock(j.Depart), clock(j.Arrive))
	}
	return fmt.Sprintf("No journey: %s and %s are connected on %s, but no bus can be caught "+
		"in time (the %s minimum change time cannot be met on any connection).",
		origin, dest, date, durationText(q.MinChange))
}

func (n *Network) stopNames(stops []int32) string {
	if len(stops) == 0 {
		return "?"
	}
	return fmt.Sprintf("%q", n.Stops[stops[0]].Name)
}

// clock formats seconds since midnight as HH:MM:SS, with "(+1 day)" after
// midnight of the next day.
func clock(sec int32) string {
	day := sec / DaySecs
	s := sec % DaySecs
	if s < 0 {
		s += DaySecs
		day--
	}
	txt := fmt.Sprintf("%02d:%02d:%02d", s/3600, (s%3600)/60, s%60)
	if day > 0 {
		txt += fmt.Sprintf(" (+%d day)", day)
	}
	return txt
}

func durationText(sec int32) string {
	if sec%60 == 0 {
		return fmt.Sprintf("%d min", sec/60)
	}
	return fmt.Sprintf("%d s", sec)
}

// Clock is the exported formatter for seconds since midnight.
func Clock(sec int32) string { return clock(sec) }
