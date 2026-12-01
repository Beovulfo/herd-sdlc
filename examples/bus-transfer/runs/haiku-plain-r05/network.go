// Package busplan plans earliest-arrival bus journeys on GTFS timetables.
//
// The search is the Connection Scan Algorithm (Dibbelt, Pajor, Strasser,
// Wagner 2013). Every vehicle movement between two consecutive stops is a
// connection; connections are scanned in departure-time order and walking
// transfers between nearby stops (footpaths) are relaxed as arrivals improve.
package busplan

import (
	"fmt"
	"sort"
	"strings"
	"time"
)

const (
	secondsPerDay = 86400
	dayFirst      = -1 // day offset of the first service day scanned (the day before the query date)
	dayKeys       = 4  // day offsets -1, 0, +1, +2 relative to the query date
	noTime        = -1
)

// dayCols maps time.Weekday (Sunday = 0) to the GTFS calendar column.
var dayCols = [7]string{"sunday", "monday", "tuesday", "wednesday", "thursday", "friday", "saturday"}

// Stop is a boarding/alighting point from stops.txt.
type Stop struct {
	ID, Name string
	Lat, Lon float64
}

// Route is a line from routes.txt.
type Route struct {
	ID, ShortName, LongName string
}

// trip is one vehicle run (a trip, or one departure generated from frequencies.txt).
type trip struct {
	id       string
	route    int32
	service  int32
	headsign string
}

// conn is one vehicle movement between two consecutive stops of a run.
// dep and arr are seconds after midnight of the run's service day.
type conn struct {
	from, to int32
	dep, arr int32
	trip     int32
	service  int32
}

type footEdge struct {
	to, secs int32
}

// service is a GTFS service pattern: weekly days plus date exceptions.
type service struct {
	days           [7]bool
	start, end     int
	added, removed map[int]bool
}

func dateInt(t time.Time) int {
	y, m, d := t.Date()
	return y*10000 + int(m)*100 + d
}

func (s *service) activeOn(day time.Time) bool {
	d := dateInt(day)
	if s.removed[d] {
		return false
	}
	if s.added[d] {
		return true
	}
	return s.start <= d && d <= s.end && s.days[int(day.Weekday())]
}

// Network is an immutable, preprocessed timetable. It is safe to share between
// goroutines; each goroutine should use its own Planner.
type Network struct {
	Stops    []Stop
	Routes   []Route
	trips    []trip // one entry per vehicle run
	conns    []conn // sorted by departure time
	services []service
	foot     [][]footEdge
	served   []bool
	// Warnings counts records that were skipped while loading, by reason.
	Warnings map[string]int

	stopByID   map[string]int32
	nameIdx    map[string][]int32 // lower-case stop name -> stops
	routeIdx   map[string]int32
	serviceIdx map[string]int32
}

func newNetwork() *Network {
	return &Network{
		stopByID:   map[string]int32{},
		nameIdx:    map[string][]int32{},
		routeIdx:   map[string]int32{},
		serviceIdx: map[string]int32{},
		Warnings:   map[string]int{},
	}
}

func (n *Network) warn(reason string) {
	n.Warnings[reason]++
}

func (n *Network) serviceIndex(id string) int32 {
	if i, ok := n.serviceIdx[id]; ok {
		return i
	}
	i := int32(len(n.services))
	n.services = append(n.services, service{})
	n.serviceIdx[id] = i
	return i
}

// Stats summarises the size of a loaded network.
type Stats struct {
	Stops, Routes, Runs, Connections, Services, Footpaths int
}

// Stats reports the size of the network.
func (n *Network) Stats() Stats {
	fp := 0
	for _, f := range n.foot {
		fp += len(f)
	}
	return Stats{
		Stops:       len(n.Stops),
		Routes:      len(n.Routes),
		Runs:        len(n.trips),
		Connections: len(n.conns),
		Services:    len(n.services),
		Footpaths:   fp,
	}
}

// FindStops resolves user input to stops. It accepts a stop_id, or a stop name
// (case-insensitive). A name shared by several platforms resolves to all of
// them. A partial name is accepted if it matches exactly one name.
func (n *Network) FindStops(query string) ([]int32, error) {
	q := strings.TrimSpace(query)
	if i, ok := n.stopByID[q]; ok {
		return []int32{i}, nil
	}
	lq := strings.ToLower(q)
	if ids, ok := n.nameIdx[lq]; ok {
		return ids, nil
	}
	var keys []string
	for k := range n.nameIdx {
		if strings.Contains(k, lq) {
			keys = append(keys, k)
		}
	}
	sort.Strings(keys)
	switch {
	case len(keys) == 0:
		return nil, fmt.Errorf("no stop matches %q", query)
	case len(keys) > 1:
		var shown []string
		for i, k := range keys {
			if i == 8 {
				break
			}
			shown = append(shown, n.Stops[n.nameIdx[k][0]].Name)
		}
		return nil, fmt.Errorf("%q matches several stops: %s", query, strings.Join(shown, "; "))
	}
	return n.nameIdx[keys[0]], nil
}

// describe returns a short human-readable list of stop names.
func (n *Network) describe(ids []int32) string {
	seen := map[string]bool{}
	var names []string
	for _, id := range ids {
		nm := n.Stops[id].Name
		if !seen[nm] {
			seen[nm] = true
			names = append(names, nm)
		}
	}
	if len(names) > 3 {
		return fmt.Sprintf("%s and %d other stops", strings.Join(names[:3], ", "), len(names)-3)
	}
	return strings.Join(names, ", ")
}

func (n *Network) anyServed(ids []int32) bool {
	for _, id := range ids {
		if n.served[id] {
			return true
		}
	}
	return false
}

func (n *Network) routeLabel(route int32) string {
	if route < 0 {
		return "?"
	}
	r := n.Routes[route]
	switch {
	case r.ShortName != "":
		return r.ShortName
	case r.LongName != "":
		return r.LongName
	}
	return r.ID
}

func anyTrue(b []bool) bool {
	for _, v := range b {
		if v {
			return true
		}
	}
	return false
}
