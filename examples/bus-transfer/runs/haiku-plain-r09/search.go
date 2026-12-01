package busplan

import "sort"

// The search is the Connection Scan Algorithm (Dibbelt, Pajor, Strasser,
// Wagner 2013). All connections are scanned once in departure-time order.
// A connection is usable when its bus was already boarded earlier in the
// scan, or when the passenger can be at its departure stop in time. Scanning
// stops as soon as no later connection can beat the best arrival found.
//
// The first connection is found by binary search, so a query only touches
// the part of the day after the requested departure time, and the scan ends
// early once the destination is settled. Memory per query is a few arrays
// sized by the number of stops and trip runs.
//
// Transfers: after getting off a bus at a stop, the passenger needs the
// change time at that stop before boarding again: the query's transfer time,
// or the transfers.txt same-stop minimum if that is longer. Walking
// transfers from transfers.txt are applied after each ride or at the origin.
// They are not chained, so walking twice in a row is not planned.

const inf int32 = 1 << 30

type labelKind uint8

const (
	labelStart labelKind = iota
	labelRide
	labelWalk
)

// label records one way of being at a stop. Labels form a tree through prev,
// which is how the journey is reconstructed after the scan.
type label struct {
	kind  labelKind
	stop  int32
	conn  int32 // ride: connection that arrives at stop
	board int32 // ride: connection where the bus was boarded
	prev  int32 // label this one continues from, -1 for the start
	at    int32 // arrival time at stop (departure time for the start)
}

type search struct {
	net *Network
	day *dayIndex
	buf int32

	arr      []int32 // earliest arrival time at each stop
	ready    []int32 // earliest time a bus can be boarded at each stop
	labelAt  []int32 // label that produced arr
	isTarget []bool
	best     int32 // earliest arrival at any destination stop so far

	labels    []label
	boardConn []int32 // per trip run: connection where it was boarded, -1 if not
	boardPrev []int32 // per trip run: label the passenger was at when boarding
}

func newSearch(n *Network, day *dayIndex, buf int32) *search {
	ns := len(n.f.stopIDs)
	s := &search{
		net:       n,
		day:       day,
		buf:       buf,
		arr:       make([]int32, ns),
		ready:     make([]int32, ns),
		labelAt:   make([]int32, ns),
		isTarget:  make([]bool, ns),
		best:      inf,
		boardConn: make([]int32, len(day.insts)),
		boardPrev: make([]int32, len(day.insts)),
	}
	for i := 0; i < ns; i++ {
		s.arr[i] = inf
		s.ready[i] = inf
		s.labelAt[i] = -1
	}
	for i := range s.boardConn {
		s.boardConn[i] = -1
	}
	return s
}

// changeTime is how long a passenger needs between getting off and boarding
// again at this stop.
func (s *search) changeTime(stop int32) int32 {
	if sm := s.net.sameStop[stop]; sm > s.buf {
		return sm
	}
	return s.buf
}

func (s *search) improve(stop, arrT, readyT, lab int32) {
	s.arr[stop] = arrT
	s.ready[stop] = readyT
	s.labelAt[stop] = lab
	if s.isTarget[stop] && arrT < s.best {
		s.best = arrT
	}
}

// relaxFootpaths extends a stop's arrival along its walking transfers.
func (s *search) relaxFootpaths(stop int32) {
	base, lab := s.arr[stop], s.labelAt[stop]
	for _, fp := range s.net.foot[stop] {
		t := base + fp.dur
		if t >= s.arr[fp.to] {
			continue
		}
		s.labels = append(s.labels, label{kind: labelWalk, stop: fp.to, prev: lab, at: t})
		s.improve(fp.to, t, t+s.changeTime(fp.to), int32(len(s.labels)-1))
	}
}

// run scans from the origin stops at time t0. It returns the label of the
// earliest arrival at a destination stop, or -1 if none is reachable.
func (s *search) run(from, to []int32, t0 int32) int32 {
	for _, t := range to {
		s.isTarget[t] = true
	}
	for _, f := range from {
		if t0 > s.arr[f] {
			continue
		}
		s.labels = append(s.labels, label{kind: labelStart, stop: f, prev: -1, at: t0})
		s.improve(f, t0, t0, int32(len(s.labels)-1)) // no change needed to start
		s.relaxFootpaths(f)
	}

	conns := s.day.conns
	start := sort.Search(len(conns), func(i int) bool { return conns[i].dep >= t0 })
	for i := start; i < len(conns); i++ {
		c := &conns[i]
		if c.dep >= s.best {
			break // later connections cannot arrive earlier than the best so far
		}
		if s.boardConn[c.inst] < 0 {
			if s.ready[c.from] > c.dep {
				continue // cannot board here in time
			}
			s.boardConn[c.inst] = int32(i)
			s.boardPrev[c.inst] = s.labelAt[c.from]
		}
		if c.arr >= s.arr[c.to] {
			continue
		}
		s.labels = append(s.labels, label{
			kind:  labelRide,
			stop:  c.to,
			conn:  int32(i),
			board: s.boardConn[c.inst],
			prev:  s.boardPrev[c.inst],
			at:    c.arr,
		})
		s.improve(c.to, c.arr, c.arr+s.changeTime(c.to), int32(len(s.labels)-1))
		s.relaxFootpaths(c.to)
	}

	for _, t := range to {
		if s.best < inf && s.arr[t] == s.best {
			return s.labelAt[t]
		}
	}
	return -1
}
