// Package planner finds earliest-arrival journeys on a public transport
// timetable read from GTFS. It uses the Connection Scan Algorithm (CSA), which
// needs no preprocessing and scans only the part of the timetable between the
// departure time and the best arrival found so far.
package planner

// secondsPerDay is the length of a service day. Times in a Network are seconds
// after the midnight of a service day and may exceed it (GTFS allows 25:10:00).
const secondsPerDay = 86400

// DefaultMaxWalkM is the default largest straight-line distance, in metres,
// between two stops for which a walking transfer is allowed.
const DefaultMaxWalkM = 400

// Stop is a boarding point. Several stops may share a name (platforms).
type Stop struct {
	ID, Name string
	Lat, Lon float64
}

// Route is a line as shown to riders.
type Route struct {
	ID, ShortName, LongName string
}

// Trip is one vehicle run. Its stop-time entries are stopSeq/depT/arrT[Off:End].
// Frequency-based trips are expanded into one Trip per run.
type Trip struct {
	ID       string
	Route    int32
	Service  int32 // index into Network.services; -1 if the calendar does not know it
	Headsign string
	Off, End int32
}

// connection is one hop of a trip: a vehicle leaves From at Dep and reaches To
// at Arr. Pos is the index of the departure entry; the arrival entry is Pos+1.
type connection struct {
	From, To int32
	Dep, Arr int32
	Trip     int32
	Pos      int32
}

// Network is an immutable, indexed timetable. It is safe for concurrent queries.
type Network struct {
	Stops  []Stop
	Routes []Route
	Trips  []Trip

	stopByID    map[string]int32
	stopsByName map[string][]int32 // keys are lower-cased stop names

	stopSeq    []int32 // stop of every stop-time entry
	depT, arrT []int32 // seconds after service-day midnight

	conns []connection // sorted by Dep, then Trip, then Pos

	services  [][]uint64 // bit i set: the service runs on feedFirst+i
	feedFirst int32      // days since 1970-01-01
	feedDays  int32

	// Walking links: stop s is linked to footTo[footOff[s]:footOff[s+1]],
	// taking footSec[...] seconds. Links are symmetric.
	footOff []int32
	footTo  []int32
	footSec []int32

	comp []int32 // connected component of each stop, ignoring time
}

// runs reports whether service svc operates on the given day.
func (n *Network) runs(svc, day int32) bool {
	if svc < 0 {
		return false
	}
	i := day - n.feedFirst
	if i < 0 || i >= n.feedDays {
		return false
	}
	return n.services[svc][i>>6]>>(uint(i)&63)&1 == 1
}

func (n *Network) routeName(r int32) string {
	if s := n.Routes[r].ShortName; s != "" {
		return s
	}
	return n.Routes[r].ID
}

// anyTripRuns reports whether any trip operates on day.
func (n *Network) anyTripRuns(day int32) bool {
	for i := range n.Trips {
		if n.runs(n.Trips[i].Service, day) {
			return true
		}
	}
	return false
}

// computeComponents groups stops that are linked by any trip or walking link.
func (n *Network) computeComponents() {
	S := len(n.Stops)
	parent := make([]int32, S)
	for i := range parent {
		parent[i] = int32(i)
	}
	find := func(x int32) int32 {
		for parent[x] != x {
			parent[x] = parent[parent[x]]
			x = parent[x]
		}
		return x
	}
	union := func(a, b int32) {
		if ra, rb := find(a), find(b); ra != rb {
			parent[ra] = rb
		}
	}
	for _, c := range n.conns {
		union(c.From, c.To)
	}
	for s := 0; s < S; s++ {
		for e := n.footOff[s]; e < n.footOff[s+1]; e++ {
			union(int32(s), n.footTo[e])
		}
	}
	n.comp = make([]int32, S)
	for i := range n.comp {
		n.comp[i] = find(int32(i))
	}
}
