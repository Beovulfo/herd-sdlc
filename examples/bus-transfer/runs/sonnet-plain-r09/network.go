package main

import (
	"time"
)

const daySeconds = 86400

// Stop is a place where buses call (or a station grouping several such places).
type Stop struct {
	ID, Name string
	Lat, Lon float64
	HasPos   bool
	Parent   string
}

// StopTime is one call of a trip. Times are seconds after the start of the
// service day and may exceed 24h.
type StopTime struct {
	Stop            int32
	Arr, Dep        int32
	NoBoard, NoExit bool
}

// Trip is one run of a bus along its stops.
type Trip struct {
	ID, Route, Headsign string
	Service             int32
	Times               []StopTime
}

// Service says on which dates a set of trips runs. Dates are YYYYMMDD.
type Service struct {
	ID         string
	Weekdays   [7]bool // indexed by time.Weekday
	Start, End int
	Added      map[int]bool
	Removed    map[int]bool
}

func (s *Service) runsOn(d time.Time) bool {
	n := dateNumber(d)
	if s.Added[n] {
		return true
	}
	if s.Removed[n] {
		return false
	}
	return n >= s.Start && n <= s.End && s.Weekdays[d.Weekday()]
}

func dateNumber(d time.Time) int {
	y, m, day := d.Date()
	return y*10000 + int(m)*100 + day
}

// Walk is a possible change from one stop to another on foot.
type Walk struct {
	To      int32
	Seconds int32
}

// connection is a hop of one trip between two consecutive stops.
type connection struct {
	dep, arr  int32
	from, to  int32
	trip, pos int32
}

// Network is the loaded timetable, ready to be queried. It is not modified by
// queries.
type Network struct {
	Stops    []Stop
	Trips    []Trip
	Services []Service
	Warnings []string

	MinChange int32
	change    []int32  // per stop: seconds to change at the same stop, -1 if forbidden
	walks     [][]Walk // per stop

	conns  []connection // in departure order
	maxArr int32

	boardings [][]boarding // per stop, used to explain failures
}

type boarding struct{ trip, pos int32 }

// build prepares the search indexes once stops, trips and walks are in place.
func (n *Network) build() {
	total := 0
	for i := range n.Trips {
		total += len(n.Trips[i].Times) - 1
	}
	// Bucket the hops by departure second. Filling the buckets trip by trip, in
	// travel order, keeps a trip's zero-length hops chained. Order between trips
	// does not matter, because changing buses always takes at least one second.
	maxDep := int32(0)
	for i := range n.Trips {
		st := n.Trips[i].Times
		maxDep = max(maxDep, st[len(st)-2].Dep)
	}
	next := make([]int, maxDep+2)
	for i := range n.Trips {
		st := n.Trips[i].Times
		for _, t := range st[:len(st)-1] {
			next[t.Dep+1]++
		}
	}
	for i := 1; i < len(next); i++ {
		next[i] += next[i-1]
	}
	n.conns = make([]connection, total)
	n.boardings = make([][]boarding, len(n.Stops))
	n.maxArr = 0
	for ti := range n.Trips {
		st := n.Trips[ti].Times
		for p := 0; p+1 < len(st); p++ {
			n.conns[next[st[p].Dep]] = connection{
				dep: st[p].Dep, arr: st[p+1].Arr,
				from: st[p].Stop, to: st[p+1].Stop,
				trip: int32(ti), pos: int32(p),
			}
			next[st[p].Dep]++
			n.maxArr = max(n.maxArr, st[p+1].Arr)
			if !st[p].NoBoard {
				n.boardings[st[p].Stop] = append(n.boardings[st[p].Stop], boarding{int32(ti), int32(p)})
			}
		}
	}
}
