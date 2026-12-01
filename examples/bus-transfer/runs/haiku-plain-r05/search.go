package busplan

import (
	"container/heap"
	"errors"
	"fmt"
	"math"
	"sort"
	"time"
)

const infTime = math.MaxInt32

// Query asks for the earliest arrival from any origin stop to any destination stop.
type Query struct {
	Origin      []int32
	Destination []int32
	// Date is local midnight of the service date the journey starts on.
	Date time.Time
	// Depart is the earliest departure, in seconds after Date's midnight.
	// It may be 0 or more; times past 24h are not needed for queries.
	Depart int
	// MinTransfer is the minimum time, in seconds, between getting off one
	// bus and boarding another (at the same stop, or after walking).
	MinTransfer int
	// Window bounds the search: departures after Depart+Window are ignored.
	// Zero means 24 hours.
	Window int
}

// NoJourneyError is returned when no journey exists within the query's window.
// Reason explains why, in plain words.
type NoJourneyError struct {
	Reason string
}

func (e *NoJourneyError) Error() string { return e.Reason }

type labelKind uint8

const (
	lOrigin labelKind = iota
	lWalk
	lRide
)

// label is an immutable record of how a stop was reached. Labels form chains
// through parent, which is what journey reconstruction walks.
type label struct {
	kind   labelKind
	stop   int32 // stop this label applies to
	from   int32 // ride: boarding stop; walk: stop walked from
	key    int32 // ride: vehicle run key (trip*dayKeys + day slot)
	dep    int32 // ride: boarding time; walk: time of leaving from
	arr    int32 // time at stop
	parent int32
}

type walkItem struct{ d, s int32 }

type walkHeap []walkItem

func (h walkHeap) Len() int            { return len(h) }
func (h walkHeap) Less(i, j int) bool  { return h[i].d < h[j].d }
func (h walkHeap) Swap(i, j int)       { h[i], h[j] = h[j], h[i] }
func (h *walkHeap) Push(x interface{}) { *h = append(*h, x.(walkItem)) }
func (h *walkHeap) Pop() interface{} {
	old := *h
	x := old[len(old)-1]
	*h = old[:len(old)-1]
	return x
}

// Planner holds the per-query scratch memory for one Network. Reuse a Planner
// for many queries to avoid allocation; do not share one between goroutines.
type Planner struct {
	n       *Network
	active  [dayKeys][]bool // active[k][service]: service runs on date Query.Date + (k-1)
	A       []int32         // earliest actual arrival at each stop
	aLbl    []int32
	R0      []int32 // earliest walk from an origin stop: boardable without a change time
	r0Lbl   []int32
	isDest  []bool
	isOrig  []bool
	reached []uint32 // reached[key]==stamp: that vehicle run has been boarded in this query
	rideLbl []int32  // latest ride label of each run
	stamp   uint32
	labels  []label
	stack   []int32
	pq      walkHeap
	buffer  int32
	bestArr int32
	bestLbl int32

	boardings       int
	originBoardings int
}

// NewPlanner allocates the scratch memory for queries on n.
func (n *Network) NewPlanner() *Planner {
	s := len(n.Stops)
	k := len(n.trips) * dayKeys
	p := &Planner{
		n:       n,
		A:       make([]int32, s),
		aLbl:    make([]int32, s),
		R0:      make([]int32, s),
		r0Lbl:   make([]int32, s),
		isDest:  make([]bool, s),
		isOrig:  make([]bool, s),
		reached: make([]uint32, k),
		rideLbl: make([]int32, k),
	}
	for ki := range p.active {
		p.active[ki] = make([]bool, len(n.services))
	}
	return p
}

func offset(ki int) int32 { return int32((ki + dayFirst) * secondsPerDay) }

func (p *Planner) reset(q Query) {
	for i := range p.A {
		p.A[i], p.R0[i] = infTime, infTime
		p.aLbl[i], p.r0Lbl[i] = -1, -1
		p.isDest[i], p.isOrig[i] = false, false
	}
	for _, d := range q.Destination {
		p.isDest[d] = true
	}
	for _, o := range q.Origin {
		p.isOrig[o] = true
	}
	p.labels = p.labels[:0]
	p.pq = p.pq[:0]
	p.stack = p.stack[:0]
	p.stamp++
	if p.stamp == 0 {
		for i := range p.reached {
			p.reached[i] = 0
		}
		p.stamp = 1
	}
	p.bestArr, p.bestLbl = infTime, -1
	p.boardings, p.originBoardings = 0, 0
	p.buffer = int32(q.MinTransfer)
}

func (p *Planner) addLabel(l label) int32 {
	p.labels = append(p.labels, l)
	return int32(len(p.labels) - 1)
}

// Plan returns the journey that arrives earliest. If none exists within the
// window it returns a *NoJourneyError explaining why.
//
// Algorithm: CSA. Connections are scanned in departure order over four
// service days (the day before to two days after the query date, so trips
// running past midnight are included). A vehicle run is boarded at stop u at
// time d when d >= A[u]+MinTransfer, or when d >= R0[u] (the stop was reached
// on foot from the origin, so no change is needed). Once a run is boarded it
// is ridden to the end without further checks. Walking transfers are relaxed
// whenever a stop's arrival time improves.
func (p *Planner) Plan(q Query) (*Journey, error) {
	if len(q.Origin) == 0 || len(q.Destination) == 0 {
		return nil, errors.New("origin and destination must each name at least one stop")
	}
	if q.Window <= 0 {
		q.Window = secondsPerDay
	}
	if q.MinTransfer < 0 {
		q.MinTransfer = 0
	}
	p.reset(q)
	for _, o := range q.Origin {
		if p.isDest[o] {
			return &Journey{Date: q.Date, Depart: q.Depart, Arrive: q.Depart}, nil
		}
	}
	n := p.n
	for ki := 0; ki < dayKeys; ki++ {
		day := q.Date.AddDate(0, 0, ki+dayFirst)
		for s := range n.services {
			p.active[ki][s] = n.services[s].activeOn(day)
		}
	}

	t0 := int32(q.Depart)
	p.walkFromOrigins(q.Origin, t0)
	for _, d := range q.Destination {
		if p.A[d] < p.bestArr {
			p.bestArr, p.bestLbl = p.A[d], p.aLbl[d]
		}
	}

	end := int64(q.Depart) + int64(q.Window)
	var cur [dayKeys]int
	for ki := range cur {
		off := offset(ki)
		cur[ki] = sort.Search(len(n.conns), func(i int) bool { return n.conns[i].dep+off >= t0 })
	}
	for {
		best, bestAbs := -1, int32(0)
		for ki := 0; ki < dayKeys; ki++ {
			c := cur[ki]
			for c < len(n.conns) && !p.active[ki][n.conns[c].service] {
				c++
			}
			cur[ki] = c
			if c == len(n.conns) {
				continue
			}
			abs := n.conns[c].dep + offset(ki)
			if best < 0 || abs < bestAbs {
				best, bestAbs = ki, abs
			}
		}
		if best < 0 || bestAbs >= p.bestArr || int64(bestAbs) > end {
			break
		}
		c := n.conns[cur[best]]
		cur[best]++
		p.ride(c, best, bestAbs, c.arr+offset(best))
	}

	if p.bestArr == infTime {
		return nil, p.explain(q)
	}
	return p.journey(q, p.bestLbl), nil
}

// walkFromOrigins computes R0: the walking-only times from the origin stops,
// using Dijkstra over the footpath graph.
func (p *Planner) walkFromOrigins(origins []int32, t0 int32) {
	h := &p.pq
	for _, o := range origins {
		if t0 < p.R0[o] {
			p.R0[o] = t0
			p.r0Lbl[o] = p.addLabel(label{kind: lOrigin, stop: o, arr: t0, parent: -1})
			heap.Push(h, walkItem{d: t0, s: o})
		}
	}
	for h.Len() > 0 {
		it := heap.Pop(h).(walkItem)
		if it.d != p.R0[it.s] {
			continue
		}
		for _, e := range p.n.foot[it.s] {
			nd := it.d + e.secs
			if nd < p.R0[e.to] {
				p.R0[e.to] = nd
				p.r0Lbl[e.to] = p.addLabel(label{
					kind: lWalk, stop: e.to, from: it.s, dep: it.d, arr: nd, parent: p.r0Lbl[it.s],
				})
				heap.Push(h, walkItem{d: nd, s: e.to})
			}
		}
	}
	copy(p.A, p.R0)
	copy(p.aLbl, p.r0Lbl)
}

// ride processes one connection. ki is the day slot and dep/arr are absolute
// times in seconds after the query date's midnight.
func (p *Planner) ride(c conn, ki int, dep, arr int32) {
	key := c.trip*dayKeys + int32(ki)
	var lbl int32
	if p.reached[key] == p.stamp {
		prev := p.rideLbl[key]
		pl := p.labels[prev]
		lbl = p.addLabel(label{kind: lRide, stop: c.to, from: pl.from, key: key, dep: pl.dep, arr: arr, parent: prev})
	} else {
		var parent int32
		switch {
		case p.R0[c.from] <= dep:
			parent = p.r0Lbl[c.from]
		case p.A[c.from] != infTime && p.A[c.from]+p.buffer <= dep:
			parent = p.aLbl[c.from]
		default:
			return
		}
		p.reached[key] = p.stamp
		p.boardings++
		if p.isOrig[c.from] {
			p.originBoardings++
		}
		lbl = p.addLabel(label{kind: lRide, stop: c.to, from: c.from, key: key, dep: dep, arr: arr, parent: parent})
	}
	p.rideLbl[key] = lbl
	p.arrive(c.to, arr, lbl)
}

func (p *Planner) setA(s, t, lbl int32) {
	p.A[s], p.aLbl[s] = t, lbl
	if p.isDest[s] && t < p.bestArr {
		p.bestArr, p.bestLbl = t, lbl
	}
}

// arrive records an arrival at s and relaxes walking transfers from it.
func (p *Planner) arrive(s, t, lbl int32) {
	if t >= p.A[s] {
		return
	}
	p.setA(s, t, lbl)
	p.stack = append(p.stack[:0], s)
	for len(p.stack) > 0 {
		v := p.stack[len(p.stack)-1]
		p.stack = p.stack[:len(p.stack)-1]
		tv, lv := p.A[v], p.aLbl[v]
		for _, e := range p.n.foot[v] {
			cand := tv + e.secs
			if cand < p.A[e.to] {
				l := p.addLabel(label{kind: lWalk, stop: e.to, from: v, dep: tv, arr: cand, parent: lv})
				p.setA(e.to, cand, l)
				p.stack = append(p.stack, e.to)
			}
		}
	}
}

// seg is one leg of a reconstructed journey, in reverse order.
type seg struct {
	ride     bool
	key      int32
	from, to int32
	dep, arr int32
}

func (p *Planner) journey(q Query, lbl int32) *Journey {
	n := p.n
	var segs []seg
	lastKey := int32(-1)
	for cur := lbl; cur >= 0; {
		l := p.labels[cur]
		switch {
		case l.kind == lOrigin:
			cur = -1
			continue
		case l.kind == lWalk:
			segs = append(segs, seg{from: l.from, to: l.stop, dep: l.dep, arr: l.arr})
			lastKey = -1
		case l.key == lastKey:
			// Same vehicle run as the later label: extend the boarding info.
			s := &segs[len(segs)-1]
			s.from, s.dep = l.from, l.dep
		default:
			segs = append(segs, seg{ride: true, key: l.key, from: l.from, to: l.stop, dep: l.dep, arr: l.arr})
			lastKey = l.key
		}
		cur = l.parent
	}

	j := &Journey{Date: q.Date, Depart: q.Depart, Arrive: int(p.bestArr)}
	prev := q.Depart
	rides := 0
	for i := len(segs) - 1; i >= 0; i-- {
		s := segs[i]
		leg := Leg{
			Walk:     !s.ride,
			FromStop: n.Stops[s.from].Name,
			FromID:   n.Stops[s.from].ID,
			ToStop:   n.Stops[s.to].Name,
			ToID:     n.Stops[s.to].ID,
			Dep:      int(s.dep),
			Arr:      int(s.arr),
		}
		if s.ride {
			t := n.trips[s.key/dayKeys]
			leg.Trip = t.id
			leg.Route = n.routeLabel(t.route)
			leg.Headsign = t.headsign
			leg.Wait = int(s.dep) - prev
			rides++
		}
		prev = int(s.arr)
		j.Legs = append(j.Legs, leg)
	}
	if rides > 1 {
		j.Transfers = rides - 1
	}
	return j
}

// explain works out why no journey was found and says so in plain words.
func (p *Planner) explain(q Query) error {
	n := p.n
	from := n.describe(q.Origin)
	to := n.describe(q.Destination)
	date := q.Date.Format("2006-01-02")
	window := fmt.Sprintf("%s and %s on %s", FormatClock(q.Depart), FormatClock(q.Depart+q.Window), date)
	switch {
	case !anyTrue(p.active[0]) && !anyTrue(p.active[1]):
		return &NoJourneyError{Reason: fmt.Sprintf("No journey: no bus service runs on %s.", date)}
	case !n.anyServed(q.Origin):
		return &NoJourneyError{Reason: fmt.Sprintf("No journey: no bus serves %s.", from)}
	case p.originBoardings == 0:
		return &NoJourneyError{Reason: fmt.Sprintf("No journey: no bus leaves %s between %s.", from, window)}
	case !n.anyServed(q.Destination):
		return &NoJourneyError{Reason: fmt.Sprintf("No journey: no bus serves %s.", to)}
	}
	return &NoJourneyError{Reason: fmt.Sprintf(
		"No journey: %s cannot be reached from %s with departures between %s, "+
			"allowing at least %d min to change buses. Try a longer search window or a shorter change time.",
		to, from, window, q.MinTransfer/60)}
}
