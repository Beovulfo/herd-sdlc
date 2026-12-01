package planner

import (
	"slices"
	"sort"
)

const inf = int32(1<<31 - 1)

type labelKind uint8

const (
	kindOrigin labelKind = iota
	kindWalk
	kindBoard
	kindAlight
)

// label is one step of a candidate journey. Labels form a tree through parent
// links, so a journey is recovered by walking back from its final label.
type label struct {
	kind   labelKind
	stop   int32
	at     int32 // physical time at stop (kindBoard: the time the vehicle leaves)
	ready  int32 // earliest time a vehicle may be boarded at stop from this label
	parent int32
	pos    int32 // kindBoard: departure entry; kindAlight: arrival entry
	trip   int32
}

// search runs CSA from the origin stops, departing at depart on day, and returns
// the earliest arrival at any destination stop, or nil if none exists.
//
// Rules: after getting off a vehicle a rider is ready minChange seconds later,
// and walking adds its duration on top. Walking starts at the origin or after
// getting off, and is one hop. Staying on the same vehicle needs no change.
//
// Labels keep the best "ready" time per stop, which decides boarding. Every
// alighting is checked for the destination, because arriving earlier with a
// later ready time can still be the best journey.
func (n *Network) search(origins, dests []int32, day, depart, minChange int32) *Journey {
	S := len(n.Stops)
	bestReady := make([]int32, S)
	bestLab := make([]int32, S)
	destWalk := make([]int32, S) // walk from this stop to the nearest destination, -1 if none
	destTarget := make([]int32, S)
	for i := range bestReady {
		bestReady[i], bestLab[i], destWalk[i] = inf, -1, -1
	}
	for _, d := range dests {
		destWalk[d], destTarget[d] = 0, d
		for e := n.footOff[d]; e < n.footOff[d+1]; e++ {
			x, w := n.footTo[e], n.footSec[e]
			if destWalk[x] < 0 || w < destWalk[x] {
				destWalk[x], destTarget[x] = w, d
			}
		}
	}

	labels := make([]label, 0, 256)
	relax := func(li int32) {
		L := labels[li]
		for e := n.footOff[L.stop]; e < n.footOff[L.stop+1]; e++ {
			x, w := n.footTo[e], n.footSec[e]
			if rd := L.ready + w; rd < bestReady[x] {
				labels = append(labels, label{kind: kindWalk, stop: x, at: L.at + w, ready: rd, parent: li})
				bestReady[x] = rd
				bestLab[x] = int32(len(labels) - 1)
			}
		}
	}

	bestAt, bestIdx, bestWalk, bestTarget := inf, int32(-1), int32(0), int32(0)
	for _, o := range origins {
		labels = append(labels, label{kind: kindOrigin, stop: o, at: depart, ready: depart, parent: -1})
		bestReady[o] = depart
		bestLab[o] = int32(len(labels) - 1)
	}
	for _, o := range origins {
		relax(bestLab[o])
		if w := destWalk[o]; w >= 0 && depart+w < bestAt {
			bestAt, bestIdx, bestWalk, bestTarget = depart+w, bestLab[o], w, destTarget[o]
		}
	}

	// Departures come from service day - 1 (its after-midnight tail) and from
	// service day. Their runs are merged in time order by two cursors over the
	// same sorted connection list. A run is identified by (trip, offset), since
	// one trip can run on two adjacent service days. Service day + 1 is not
	// searched, so a journey never waits for tomorrow's timetable.
	var cur [2]int
	for ki := range cur {
		want := depart - int32(ki-1)*secondsPerDay
		cur[ki] = sort.Search(len(n.conns), func(i int) bool { return n.conns[i].Dep >= want })
	}
	onTrip := make([]int32, 2*len(n.Trips))
	for i := range onTrip {
		onTrip[i] = -1
	}

	for {
		pick, pickAbs := -1, inf
		for ki := 0; ki < 2; ki++ {
			k := int32(ki - 1)
			c := cur[ki]
			for c < len(n.conns) && !n.runs(n.Trips[n.conns[c].Trip].Service, day+k) {
				c++
			}
			cur[ki] = c
			if c < len(n.conns) {
				if abs := n.conns[c].Dep + k*secondsPerDay; abs < pickAbs {
					pick, pickAbs = ki, abs
				}
			}
		}
		// Connections are processed in time order; nothing later can beat bestAt.
		if pick < 0 || pickAbs >= bestAt {
			break
		}
		c := n.conns[cur[pick]]
		cur[pick]++
		k := int32(pick - 1)
		inst := c.Trip*2 + int32(pick)
		bl := onTrip[inst]
		if bl < 0 {
			L := bestLab[c.From]
			if L < 0 || labels[L].ready > pickAbs {
				continue
			}
			labels = append(labels, label{kind: kindBoard, stop: c.From, at: pickAbs, ready: pickAbs, parent: L, pos: c.Pos, trip: c.Trip})
			bl = int32(len(labels) - 1)
			onTrip[inst] = bl
		}
		arr := c.Arr + k*secondsPerDay
		to := c.To
		dw := destWalk[to]
		isDest := dw >= 0 && arr+dw < bestAt
		ready := arr + minChange
		improves := ready < bestReady[to]
		if !isDest && !improves {
			continue
		}
		labels = append(labels, label{kind: kindAlight, stop: to, at: arr, ready: ready, parent: bl, pos: c.Pos + 1, trip: c.Trip})
		ai := int32(len(labels) - 1)
		if isDest {
			bestAt, bestIdx, bestWalk, bestTarget = arr+dw, ai, dw, destTarget[to]
		}
		if improves {
			bestReady[to], bestLab[to] = ready, ai
			relax(ai)
		}
	}

	if bestIdx < 0 {
		return nil
	}
	return n.buildJourney(labels, bestIdx, bestWalk, bestTarget, bestAt)
}

// buildJourney turns the label chain ending at last (plus an optional final
// walk to target) into a list of legs.
func (n *Network) buildJourney(labels []label, last, walk, target, arrive int32) *Journey {
	var chain []int32
	for i := last; i >= 0; i = labels[i].parent {
		chain = append(chain, i)
	}
	slices.Reverse(chain)

	j := &Journey{Arrive: arrive}
	for k := 1; k < len(chain); k++ {
		cur, prev := labels[chain[k]], labels[chain[k-1]]
		switch cur.kind {
		case kindWalk:
			j.Legs = append(j.Legs, n.walkLeg(prev.stop, cur.stop, prev.at, cur.at))
		case kindAlight:
			j.Legs = append(j.Legs, n.busLeg(prev, cur))
		}
	}
	if walk > 0 {
		L := labels[last]
		j.Legs = append(j.Legs, n.walkLeg(L.stop, target, L.at, arrive))
	}
	if len(j.Legs) == 0 {
		return nil
	}
	j.Depart = j.Legs[0].Depart
	buses := 0
	for _, l := range j.Legs {
		if l.Mode == ModeBus {
			buses++
		}
	}
	if buses > 1 {
		j.Transfers = buses - 1
	}
	return j
}

func (n *Network) busLeg(board, alight label) Leg {
	t := n.Trips[board.trip]
	names := make([]string, 0, alight.pos-board.pos+1)
	for p := board.pos; p <= alight.pos; p++ {
		names = append(names, n.Stops[n.stopSeq[p]].Name)
	}
	return Leg{
		Mode:     ModeBus,
		Route:    n.routeName(t.Route),
		Headsign: t.Headsign,
		TripID:   t.ID,
		From:     n.Stops[board.stop].Name,
		FromID:   n.Stops[board.stop].ID,
		To:       n.Stops[alight.stop].Name,
		ToID:     n.Stops[alight.stop].ID,
		Depart:   board.at,
		Arrive:   alight.at,
		Stops:    names,
	}
}

func (n *Network) walkLeg(from, to, depart, arrive int32) Leg {
	return Leg{
		Mode:   ModeWalk,
		From:   n.Stops[from].Name,
		FromID: n.Stops[from].ID,
		To:     n.Stops[to].Name,
		ToID:   n.Stops[to].ID,
		Depart: depart,
		Arrive: arrive,
	}
}
