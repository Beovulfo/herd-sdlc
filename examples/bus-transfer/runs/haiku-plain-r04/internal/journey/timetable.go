// Package journey finds the earliest-arrival journey between two stops of a
// bus network, using the Connection Scan Algorithm (Dibbelt, Pajor, Strasser,
// Wagner, 2013).
//
// The timetable is a list of elementary connections ("bus X leaves stop A at
// time t and reaches stop B at time u"), sorted by departure time. A query
// scans that list once from the departure time onwards, so its cost depends
// on the part of the day it has to look at, not on the size of the network
// beyond that.
package journey

import (
	"errors"
	"fmt"
	"sort"
	"strings"
	"time"

	"busplan/internal/gtfs"
)

const daySecs int32 = 86400

// Conn is one elementary connection: a vehicle travelling between two
// consecutive stops of a trip.
type Conn struct {
	From, To int32 // stop indexes
	Dep, Arr int32 // seconds after service-day midnight
	Trip     int32 // index into Timetable.Trips
	Seq      int32 // position of this segment within its trip
	Service  int32 // index into Timetable.services
	BoardOK  bool  // passengers may board at From
	AlightOK bool  // passengers may alight at To
}

// TripInfo is what the planner reports about a trip.
type TripInfo struct {
	ID       string
	Route    string // short name, else long name, else route id
	Headsign string
}

// Timetable is an indexed, immutable network ready for queries.
type Timetable struct {
	StopNames []string
	Trips     []TripInfo
	Conns     []Conn // sorted by (Dep, Trip, Seq)

	stopByID    map[string]int32
	stopsByName map[string][]int32 // lower-case name -> stops
	nameDisplay map[string]string  // lower-case name -> name as written in the feed
	services    []*gtfs.Service
	adjStart    []int32 // CSR forward adjacency over stops, used for reachability
	adj         []int32
}

// Build indexes a loaded feed. It is O(connections log connections).
func Build(feed *gtfs.Feed) *Timetable {
	tt := &Timetable{
		StopNames:   make([]string, len(feed.Stops)),
		stopByID:    make(map[string]int32, len(feed.Stops)),
		stopsByName: map[string][]int32{},
		nameDisplay: map[string]string{},
	}
	for i, s := range feed.Stops {
		name := s.Name
		if name == "" {
			name = s.ID
		}
		tt.StopNames[i] = name
		tt.stopByID[s.ID] = int32(i)
		key := strings.ToLower(name)
		tt.stopsByName[key] = append(tt.stopsByName[key], int32(i))
		if _, ok := tt.nameDisplay[key]; !ok {
			tt.nameDisplay[key] = name
		}
	}

	svcIdx := map[string]int32{}
	n := 0
	for _, t := range feed.Trips {
		if len(t.Times) > 1 {
			n += len(t.Times) - 1
		}
	}
	tt.Conns = make([]Conn, 0, n)
	tt.Trips = make([]TripInfo, 0, len(feed.Trips))
	for ti, t := range feed.Trips {
		route := feed.Routes[t.RouteID]
		name := route.ShortName
		if name == "" {
			name = route.LongName
		}
		if name == "" {
			name = t.RouteID
		}
		tt.Trips = append(tt.Trips, TripInfo{ID: t.ID, Route: name, Headsign: t.Headsign})

		svc, ok := svcIdx[t.ServiceID]
		if !ok {
			svc = int32(len(tt.services))
			svcIdx[t.ServiceID] = svc
			tt.services = append(tt.services, feed.Services[t.ServiceID]) // nil = never runs
		}
		for i := 0; i+1 < len(t.Times); i++ {
			a, b := t.Times[i], t.Times[i+1]
			tt.Conns = append(tt.Conns, Conn{
				From: a.Stop, To: b.Stop,
				Dep: a.Dep, Arr: b.Arr,
				Trip: int32(ti), Seq: int32(i), Service: svc,
				BoardOK: a.CanBoard, AlightOK: b.CanAlight,
			})
		}
	}
	// Ties on departure are broken by trip and position, so the segments of a
	// trip always come in travel order even when they depart at the same second.
	sort.Slice(tt.Conns, func(i, j int) bool {
		a, b := &tt.Conns[i], &tt.Conns[j]
		if a.Dep != b.Dep {
			return a.Dep < b.Dep
		}
		if a.Trip != b.Trip {
			return a.Trip < b.Trip
		}
		return a.Seq < b.Seq
	})
	tt.buildAdjacency()
	return tt
}

func (tt *Timetable) buildAdjacency() {
	n := len(tt.StopNames)
	tt.adjStart = make([]int32, n+1)
	for _, c := range tt.Conns {
		tt.adjStart[c.From+1]++
	}
	for i := 0; i < n; i++ {
		tt.adjStart[i+1] += tt.adjStart[i]
	}
	tt.adj = make([]int32, len(tt.Conns))
	next := append([]int32(nil), tt.adjStart[:n]...)
	for _, c := range tt.Conns {
		tt.adj[next[c.From]] = c.To
		next[c.From]++
	}
}

// FindStops resolves a user-supplied stop. It accepts a stop_id, or a stop
// name (case-insensitive). A name that is not exact must be a substring of
// exactly one name. A name shared by several stops means all of them.
func (tt *Timetable) FindStops(q string) ([]int32, error) {
	q = strings.TrimSpace(q)
	if q == "" {
		return nil, errors.New("empty stop name")
	}
	if s, ok := tt.stopByID[q]; ok {
		return []int32{s}, nil
	}
	lq := strings.ToLower(q)
	if s, ok := tt.stopsByName[lq]; ok {
		return s, nil
	}
	var matches []string
	for name := range tt.stopsByName {
		if strings.Contains(name, lq) {
			matches = append(matches, name)
		}
	}
	sort.Strings(matches)
	switch len(matches) {
	case 0:
		return nil, fmt.Errorf("no stop matches %q", q)
	case 1:
		return tt.stopsByName[matches[0]], nil
	default:
		shown := make([]string, 0, 8)
		for _, m := range matches[:min(len(matches), 8)] {
			shown = append(shown, tt.nameDisplay[m])
		}
		return nil, fmt.Errorf("%q is ambiguous, it matches %d stop names: %s", q, len(matches), strings.Join(shown, ", "))
	}
}

// activeDays reports, for the service day date (yyyymmdd) and the day before,
// which services run. Index 0 is the day itself, index 1 the previous day,
// whose trips after midnight reach into the query day.
func (tt *Timetable) activeDays(date int) [2][]bool {
	var out [2][]bool
	t := time.Date(date/10000, time.Month((date/100)%100), date%100, 12, 0, 0, 0, time.UTC)
	days := [2]int{date, DateKey(t.AddDate(0, 0, -1))}
	for k := range days {
		out[k] = make([]bool, len(tt.services))
		for i, s := range tt.services {
			out[k][i] = s.Active(days[k])
		}
	}
	return out
}

// DateKey converts a date to yyyymmdd, the form used for service dates.
func DateKey(t time.Time) int {
	return t.Year()*10000 + int(t.Month())*100 + t.Day()
}

// FormatTime renders seconds after service-day midnight as HH:MM. Times past
// midnight get a "+1d" suffix, so 25:10 shows as "01:10 +1d".
func FormatTime(s int32) string {
	days := s / daySecs
	rem := s % daySecs
	out := fmt.Sprintf("%02d:%02d", rem/3600, (rem%3600)/60)
	if days > 0 {
		out += fmt.Sprintf(" +%dd", days)
	}
	return out
}
