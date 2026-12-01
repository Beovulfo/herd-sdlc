package main

// Earliest arrival search using RAPTOR (round k = journeys with k buses).

import (
	"encoding/binary"
	"math"
	"slices"
	"sort"
	"time"
)

const never = int32(math.MaxInt32)

// route is a group of trips with the same stop sequence in which no trip
// overtakes another, so the first catchable trip is always the best one.
type route struct {
	stops    []int32
	noPick   []bool
	noDrop   []bool
	trips    []*Trip // sorted; times are non-decreasing at every position
	lastTime int32
}

type routeAt struct{ route, pos int32 }

type Network struct {
	Stops    []Stop
	Services []Service
	routes   []route
	atStop   [][]routeAt
	walks    [][]Footpath
	change   []int32 // minimum change time at the same stop, -1 = not allowed
	minWalk  int32   // minimum time for a change that involves walking
	lookback int     // how many earlier service days can still be running
}

// NewNetwork indexes the input. minChange is in seconds.
func NewNetwork(in *Input, minChange int32) *Network {
	n := &Network{
		Stops: in.Stops, Services: in.Services, minWalk: minChange,
		atStop: make([][]routeAt, len(in.Stops)),
		walks:  make([][]Footpath, len(in.Stops)),
		change: make([]int32, len(in.Stops)),
	}
	n.buildRoutes(in.Trips)
	n.buildTransfers(in.Transfers, minChange)
	return n
}

func (n *Network) buildRoutes(trips []Trip) {
	groups := map[string][]*Trip{}
	var keys []string
	var buf []byte
	var maxTime int32
	for i := range trips {
		t := &trips[i]
		buf = buf[:0]
		for _, s := range t.Times {
			flags := uint32(0)
			if s.NoPickup {
				flags |= 1
			}
			if s.NoDropoff {
				flags |= 2
			}
			buf = binary.LittleEndian.AppendUint32(buf, uint32(s.Stop)<<2|flags)
		}
		k := string(buf)
		if _, ok := groups[k]; !ok {
			keys = append(keys, k)
		}
		groups[k] = append(groups[k], t)
		maxTime = max(maxTime, t.Times[len(t.Times)-1].Dep)
	}
	n.lookback = int(maxTime / daySec)

	for _, k := range keys {
		g := groups[k]
		slices.SortStableFunc(g, func(a, b *Trip) int {
			for i := range a.Times {
				if d := a.Times[i].Dep - b.Times[i].Dep; d != 0 {
					return int(d)
				}
				if d := a.Times[i].Arr - b.Times[i].Arr; d != 0 {
					return int(d)
				}
			}
			return 0
		})
		// Split so that no trip in a route overtakes another.
		var lanes [][]*Trip
	next:
		for _, t := range g {
			for i := range lanes {
				if follows(t, lanes[i][len(lanes[i])-1]) {
					lanes[i] = append(lanes[i], t)
					continue next
				}
			}
			lanes = append(lanes, []*Trip{t})
		}
		for _, lane := range lanes {
			first := lane[0].Times
			r := route{trips: lane, lastTime: lane[len(lane)-1].Times[len(first)-1].Dep}
			id := int32(len(n.routes))
			for pos, s := range first {
				r.stops = append(r.stops, s.Stop)
				r.noPick = append(r.noPick, s.NoPickup)
				r.noDrop = append(r.noDrop, s.NoDropoff)
				n.atStop[s.Stop] = append(n.atStop[s.Stop], routeAt{id, int32(pos)})
			}
			n.routes = append(n.routes, r)
		}
	}
}

// follows reports whether b is nowhere earlier than a.
func follows(b, a *Trip) bool {
	for i := range a.Times {
		if b.Times[i].Arr < a.Times[i].Arr || b.Times[i].Dep < a.Times[i].Dep {
			return false
		}
	}
	return true
}

func (n *Network) buildTransfers(list []Transfer, minChange int32) {
	children := map[string][]int32{}
	for i, s := range n.Stops {
		n.change[i] = minChange
		if s.Parent != "" {
			children[s.Parent] = append(children[s.Parent], int32(i))
		}
	}
	expand := func(s int32) []int32 {
		if c := children[n.Stops[s].ID]; len(c) > 0 {
			return c
		}
		return []int32{s}
	}
	walk := map[[2]int32]int32{} // -1 = forbidden
	// Platforms of one station are connected unless transfers.txt says otherwise.
	for _, c := range children {
		for _, a := range c {
			for _, b := range c {
				if a != b {
					walk[[2]int32{a, b}] = 0
				}
			}
		}
	}
	apply := func(a, b int32, t Transfer) {
		v := int32(t.Min)
		if t.Type != 2 {
			v = 0
		}
		forbidden := t.Type == 3
		switch {
		case a == b && forbidden:
			n.change[a] = -1
		case a == b:
			n.change[a] = max(minChange, v)
		case forbidden:
			walk[[2]int32{a, b}] = -1
		default:
			walk[[2]int32{a, b}] = v
		}
	}
	// Station-wide rows first, so that stop specific rows override them.
	for _, wide := range []bool{true, false} {
		for _, t := range list {
			from, to := expand(t.From), expand(t.To)
			if (len(children[n.Stops[t.From].ID]) > 0 || len(children[n.Stops[t.To].ID]) > 0) != wide {
				continue
			}
			for _, a := range from {
				for _, b := range to {
					apply(a, b, t)
				}
			}
		}
	}
	for k, v := range walk {
		if v >= 0 {
			n.walks[k[0]] = append(n.walks[k[0]], Footpath{To: k[1], Walk: v})
		}
	}
	for _, w := range n.walks {
		sort.Slice(w, func(i, j int) bool { return w[i].To < w[j].To })
	}
}

// Leg is one part of a journey. Times are seconds after midnight of the query date.
type Leg struct {
	Walk        bool
	From, To    int32
	Dep, Arr    int32
	Line        string
	Headsign    string
	TripID      string
	StopsRidden int
}

type Journey struct {
	Departure, Arrival int32
	Legs               []Leg
}

func (j *Journey) Buses() (n int) {
	for _, l := range j.Legs {
		if !l.Walk {
			n++
		}
	}
	return
}

type ride struct {
	route, trip, day, from, to, prev int32
}

type label struct {
	time int32
	ride int32 // ride that led here, -1 = from the origin
}

// Plan returns the journey from any origin to any target that arrives earliest
// (and, among those, uses the fewest buses), or nil if there is none using
// service days up to date+daysAhead.
func (n *Network) Plan(origins, targets []int32, date time.Time, depart int32, daysAhead int) *Journey {
	ns := len(n.Stops)
	isTarget := make([]bool, ns)
	for _, t := range targets {
		isTarget[t] = true
	}
	for _, o := range origins {
		if isTarget[o] {
			return &Journey{Departure: depart, Arrival: depart}
		}
	}

	// active[d][service] for service day offset d-lookback.
	active := make([][]bool, n.lookback+daysAhead+1)
	for d := range active {
		day := date.AddDate(0, 0, d-n.lookback)
		active[d] = make([]bool, len(n.Services))
		for s := range n.Services {
			active[d][s] = n.Services[s].ActiveOn(day)
		}
	}

	ready := make([]label, ns) // earliest time a bus can be boarded at the stop
	busArr := make([]int32, ns)
	for i := range ready {
		ready[i] = label{never, -1}
		busArr[i] = never
	}
	var rides []ride
	best := never
	bestRide, bestEnd := int32(-1), int32(-1) // last ride and final stop
	var marked []int32
	isMarked := make([]bool, ns)
	improve := func(s, t, r int32) {
		if t >= ready[s].time || t >= best {
			return
		}
		ready[s] = label{t, r}
		if !isMarked[s] {
			isMarked[s] = true
			marked = append(marked, s)
		}
	}
	reach := func(s, t, r int32) {
		if t < best {
			best, bestEnd, bestRide = t, s, r
		}
	}
	// Walks before the first bus: keep the shortest one to each stop.
	walkStart := map[int32]int32{} // stop -> origin walked from
	walkLen := map[int32]int32{}
	for _, o := range origins {
		improve(o, depart, -1)
	}
	for _, o := range origins {
		for _, w := range n.walks[o] {
			if old, ok := walkLen[w.To]; ok && old <= w.Walk {
				continue
			}
			walkLen[w.To], walkStart[w.To] = w.Walk, o
			improve(w.To, depart+w.Walk, -1)
			if isTarget[w.To] {
				reach(w.To, depart+w.Walk, -1)
			}
		}
	}

	queue := make([]int32, len(n.routes)) // first position to scan, -1 = not queued
	for i := range queue {
		queue[i] = -1
	}
	var queued, arrived []int32
	isArrived := make([]bool, ns)
	lastRide := make([]int32, ns)
	type onboard struct{ trip, from, prev int32 }
	cur := make([]onboard, len(active))

	for len(marked) > 0 {
		queued = queued[:0]
		for _, s := range marked {
			for _, ra := range n.atStop[s] {
				if q := queue[ra.route]; q < 0 {
					queue[ra.route] = ra.pos
					queued = append(queued, ra.route)
				} else if ra.pos < q {
					queue[ra.route] = ra.pos
				}
			}
		}
		arrived = arrived[:0]
		for _, ri := range queued {
			r := &n.routes[ri]
			start := queue[ri]
			queue[ri] = -1
			// One current trip per service day, since days may overlap.
			for d := range cur {
				cur[d] = onboard{trip: int32(len(r.trips))}
			}
			for pos := int(start); pos < len(r.stops); pos++ {
				s := r.stops[pos]
				for d := range cur {
					c := &cur[d]
					if int(c.trip) == len(r.trips) {
						continue
					}
					if !r.noDrop[pos] {
						arr := r.trips[c.trip].Times[pos].Arr + int32((d-n.lookback)*daySec)
						if arr < busArr[s] && arr < best {
							busArr[s] = arr
							lastRide[s] = int32(len(rides))
							rides = append(rides, ride{ri, c.trip, int32(d - n.lookback), c.from, int32(pos), c.prev})
							if !isArrived[s] {
								isArrived[s] = true
								arrived = append(arrived, s)
							}
							if isTarget[s] {
								reach(s, arr, lastRide[s])
							}
						}
					}
				}
				if !isMarked[s] || r.noPick[pos] || pos == len(r.stops)-1 {
					continue
				}
				for d := range cur {
					shift := int32((d - n.lookback) * daySec)
					want := ready[s].time - shift
					// Skip days with nothing left, or nothing early enough to help.
					if want > r.lastTime || r.trips[0].Times[pos].Dep+shift >= best {
						continue
					}
					c := &cur[d]
					// Only trips earlier than the current one are of interest.
					i := sort.Search(int(c.trip), func(i int) bool { return r.trips[i].Times[pos].Dep >= want })
					for i < int(c.trip) && !active[d][r.trips[i].Service] {
						i++
					}
					if i < int(c.trip) {
						*c = onboard{int32(i), int32(pos), ready[s].ride}
					}
				}
			}
		}
		for _, s := range marked {
			isMarked[s] = false
		}
		marked = marked[:0]
		// Changes: only now, so that a round adds exactly one bus.
		for _, s := range arrived {
			isArrived[s] = false
			arr, r := busArr[s], lastRide[s]
			if n.change[s] >= 0 {
				improve(s, arr+n.change[s], r)
			}
			for _, w := range n.walks[s] {
				if isTarget[w.To] {
					reach(w.To, arr+w.Walk, r)
				}
				improve(w.To, arr+max(w.Walk, n.minWalk), r)
			}
		}
	}

	if best == never {
		return nil
	}

	// Rebuild the legs backwards.
	var chain []ride
	for r := bestRide; r >= 0; r = rides[r].prev {
		chain = append(chain, rides[r])
	}
	slices.Reverse(chain)
	j := &Journey{Departure: depart, Arrival: best}
	at, clock := int32(-1), depart
	walkTo := func(to, arr int32) {
		j.Legs = append(j.Legs, Leg{Walk: true, From: at, To: to, Dep: clock, Arr: arr})
		at, clock = to, arr
	}
	walkTime := func(a, b int32) int32 {
		for _, w := range n.walks[a] {
			if w.To == b {
				return w.Walk
			}
		}
		return 0
	}
	for i, c := range chain {
		r := &n.routes[c.route]
		t := r.trips[c.trip]
		from, to := r.stops[c.from], r.stops[c.to]
		shift := c.day * daySec
		if i == 0 {
			at = from
			// A walk is needed if boarding was only possible by walking there.
			if !slices.Contains(origins, from) {
				at = walkStart[from]
				walkTo(from, depart+walkTime(at, from))
			}
		} else if at != from {
			walkTo(from, clock+walkTime(at, from))
		}
		j.Legs = append(j.Legs, Leg{
			From: from, To: to, Dep: t.Times[c.from].Dep + shift, Arr: t.Times[c.to].Arr + shift,
			Line: t.Line, Headsign: t.Headsign, TripID: t.ID, StopsRidden: int(c.to - c.from),
		})
		at, clock = to, t.Times[c.to].Arr+shift
	}
	if len(chain) == 0 {
		at = walkStart[bestEnd]
		walkTo(bestEnd, best)
	} else if at != bestEnd {
		walkTo(bestEnd, best)
	}
	return j
}

// Connected reports whether any sequence of lines and walks leads from an
// origin to a target, ignoring all times. Used to explain failures.
func (n *Network) Connected(origins, targets []int32) bool {
	seen := make([]bool, len(n.Stops))
	var todo []int32
	add := func(s int32) {
		if !seen[s] {
			seen[s] = true
			todo = append(todo, s)
		}
	}
	for _, o := range origins {
		add(o)
		for _, w := range n.walks[o] {
			add(w.To)
		}
	}
	scanned := make([]int32, len(n.routes)) // positions >= len-scanned are done
	for i := 0; i < len(todo); i++ {
		s := todo[i]
		for _, ra := range n.atStop[s] {
			r := &n.routes[ra.route]
			if r.noPick[ra.pos] {
				continue
			}
			end := len(r.stops) - int(scanned[ra.route])
			for p := int(ra.pos) + 1; p < end; p++ {
				if !r.noDrop[p] {
					add(r.stops[p])
				}
			}
			scanned[ra.route] = max(scanned[ra.route], int32(len(r.stops)-int(ra.pos)-1))
		}
		for _, w := range n.walks[s] {
			add(w.To)
		}
	}
	for _, t := range targets {
		if seen[t] {
			return true
		}
	}
	return false
}
