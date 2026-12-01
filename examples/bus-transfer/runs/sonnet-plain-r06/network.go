package main

import (
	"slices"
	"sort"
	"time"
)

const (
	daySeconds = 24 * 60 * 60
	never      = int32(1<<31 - 1)
)

// Network is the timetable in the form the search needs. It is read-only once
// finish has run, so any number of searches may use it at the same time.
type Network struct {
	Stops    []Stop
	Routes   []string // display name of each route
	Services []Service
	Patterns []Pattern
	Warnings []string

	stopIndex map[string]int32
	served    [][]patternPos // for each stop, where it appears in patterns
	walks     [][]Walk       // for each stop, other stops reachable on foot
	change    []int32        // seconds needed to change at a stop; never = not allowed
	maxTime   int32          // latest time in any trip, may exceed 24h
	minChange int32
	raw       []rawTrip // trips waiting to be grouped by finish
}

type Stop struct {
	ID, Name, Parent string
	Lat, Lon         float64
	HasPos           bool
}

// Walk is a change between two different stops.
type Walk struct {
	To      int32
	Seconds int32 // walking time
}

// Service says on which dates a trip runs.
type Service struct {
	Always     bool
	Weekdays   [7]bool // indexed by time.Weekday
	Start, End int     // yyyymmdd
	Added      map[int]bool
	Removed    map[int]bool
}

func (s *Service) runsOn(d time.Time) bool {
	if s.Always {
		return true
	}
	n := d.Year()*10000 + int(d.Month())*100 + d.Day()
	if s.Removed[n] {
		return false
	}
	if s.Added[n] {
		return true
	}
	return n >= s.Start && n <= s.End && s.Weekdays[d.Weekday()]
}

// Pattern is a set of trips of one route that call at the same stops in the
// same order and never overtake each other.
type Pattern struct {
	Route             int32
	Stops             []int32
	CanBoard, CanExit []bool
	Trips             []Trip // sorted; each is no earlier than the one before at every stop
}

type Trip struct {
	ID, Headsign string
	Service      int32
	Arr, Dep     []int32 // seconds after the start of the service day
}

type patternPos struct{ pattern, pos int32 }

type rawTrip struct {
	route             int32
	stops             []int32
	canBoard, canExit []bool
	trip              Trip
}

// finish groups the raw trips into patterns and builds the stop index.
func (n *Network) finish() {
	groups := map[string][]int{}
	var order []string
	var key []byte
	for i := range n.raw {
		r := &n.raw[i]
		key = key[:0]
		key = appendInt(key, r.route)
		for j, s := range r.stops {
			key = appendInt(key, s)
			var f byte
			if r.canBoard[j] {
				f |= 1
			}
			if r.canExit[j] {
				f |= 2
			}
			key = append(key, f)
		}
		k := string(key)
		if _, ok := groups[k]; !ok {
			order = append(order, k)
		}
		groups[k] = append(groups[k], i)
	}

	for _, k := range order {
		ids := groups[k]
		sort.SliceStable(ids, func(a, b int) bool {
			x, y := &n.raw[ids[a]].trip, &n.raw[ids[b]].trip
			if c := slices.Compare(x.Dep, y.Dep); c != 0 {
				return c < 0
			}
			return slices.Compare(x.Arr, y.Arr) < 0
		})
		first := len(n.Patterns)
		for _, id := range ids {
			r := &n.raw[id]
			// A trip that overtakes (or is overtaken) goes into another chain.
			p := first
			for ; p < len(n.Patterns); p++ {
				t := n.Patterns[p].Trips
				if notEarlier(&r.trip, &t[len(t)-1]) {
					break
				}
			}
			if p == len(n.Patterns) {
				n.Patterns = append(n.Patterns, Pattern{Route: r.route, Stops: r.stops, CanBoard: r.canBoard, CanExit: r.canExit})
			}
			n.Patterns[p].Trips = append(n.Patterns[p].Trips, r.trip)
			n.maxTime = max(n.maxTime, r.trip.Arr[len(r.trip.Arr)-1])
		}
	}
	n.raw = nil

	n.served = make([][]patternPos, len(n.Stops))
	for p := range n.Patterns {
		for i, s := range n.Patterns[p].Stops {
			n.served[s] = append(n.served[s], patternPos{int32(p), int32(i)})
		}
	}
}

func notEarlier(a, b *Trip) bool {
	for i := range a.Dep {
		if a.Dep[i] < b.Dep[i] || a.Arr[i] < b.Arr[i] {
			return false
		}
	}
	return true
}

func appendInt(b []byte, v int32) []byte {
	return append(b, byte(v), byte(v>>8), byte(v>>16), byte(v>>24))
}
