package busplanner

import (
	"fmt"
	"math"
	"slices"
	"strings"
	"time"
)

// Stop is a place where buses stop.
type Stop struct {
	ID, Name string
	Lat, Lon float64
}

// Trip is one bus run: its stops in order with arrival and departure times.
// Times are seconds after midnight of the trip's service day; they may exceed
// 86400 for trips that run past midnight (as GTFS allows).
type Trip struct {
	ID      string
	Route   int32   // index into Timetable.Routes
	Service int32   // index into Timetable.services
	Stops   []int32 // stop index per position
	Arr     []int32
	Dep     []int32
}

// connection is one hop of a trip: from one stop to the next one.
type connection struct {
	Dep, Arr int32 // seconds after midnight of the service day
	From, To int32
	Trip     int32
	Seq      int32 // position of From within the trip
}

// Timetable is an indexed GTFS feed. It is read-only after Load and can be
// shared between planners.
type Timetable struct {
	Stops    []Stop
	Routes   []string // display name per route index
	Trips    []Trip   // one entry per bus run (frequency trips are expanded)
	Warnings []string // data problems found while loading

	conns    []connection // sorted by departure time of day
	services [][]int32    // per service: sorted day numbers it runs on
	stopIdx  map[string]int32
	depStart []int32 // CSR index: connections leaving each stop
	depConn  []int32
	comp     []int32 // connected component of each stop, ignoring time
}

// runsOn reports whether trip's service operates on the given service day.
func (tt *Timetable) runsOn(trip int32, day int64) bool {
	_, ok := slices.BinarySearch(tt.services[tt.Trips[trip].Service], int32(day))
	return ok
}

// FindStops resolves a user-supplied stop to one or more stop indexes.
//
// A stop_id matches exactly one stop. Otherwise the name is matched
// case-insensitively: an exact name matches every stop with that name (for
// example all platforms of one station), and a partial name matches if all
// the matching stops share one name.
func (tt *Timetable) FindStops(query string) ([]int32, error) {
	q := strings.TrimSpace(query)
	if q == "" {
		return nil, fmt.Errorf("empty stop name")
	}
	if i, ok := tt.stopIdx[q]; ok {
		return []int32{i}, nil
	}
	lq := strings.ToLower(q)
	var exact, partial []int32
	for i := range tt.Stops {
		name := strings.ToLower(tt.Stops[i].Name)
		switch {
		case name == lq:
			exact = append(exact, int32(i))
		case strings.Contains(name, lq):
			partial = append(partial, int32(i))
		}
	}
	if len(exact) > 0 {
		return exact, nil
	}
	if len(partial) == 0 {
		return nil, fmt.Errorf("no stop matches %q", q)
	}
	names := map[string]bool{}
	for _, i := range partial {
		names[tt.Stops[i].Name] = true
	}
	if len(names) > 1 {
		list := make([]string, 0, 8)
		for _, i := range partial {
			if len(list) == 8 {
				break
			}
			list = append(list, fmt.Sprintf("%q (id %s)", tt.Stops[i].Name, tt.Stops[i].ID))
		}
		return nil, fmt.Errorf("%q matches several stops: %s; be more specific or give a stop_id", q, strings.Join(list, ", "))
	}
	return partial, nil
}

// nextDeparture returns the earliest time at or after `after` at which a bus
// leaves one of stops, looking at most horizonDays ahead.
func (tt *Timetable) nextDeparture(stops []int32, after, horizonDays int64) (int64, bool) {
	best := int64(math.MaxInt64)
	limit := after + horizonDays*daySeconds
	for _, s := range stops {
		for _, ci := range tt.depConn[tt.depStart[s]:tt.depStart[s+1]] {
			cn := tt.conns[ci]
			for day := floorDiv(after-int64(cn.Dep), daySeconds); ; day++ {
				t := day*daySeconds + int64(cn.Dep)
				if t >= best || t > limit {
					break
				}
				if t >= after && tt.runsOn(cn.Trip, day) {
					best = t
					break
				}
			}
		}
	}
	return best, best != math.MaxInt64
}

// ParseDeparture parses a departure time. Accepted forms are
// "2006-01-02 15:04[:05]" and "15:04[:05]" (the latter uses the date of now).
// The result is seconds in the same naive local time used everywhere else.
func ParseDeparture(s string, now time.Time) (int64, error) {
	s = strings.TrimSpace(s)
	for _, layout := range []string{"2006-01-02 15:04:05", "2006-01-02 15:04", "2006-01-02T15:04"} {
		if t, err := time.Parse(layout, s); err == nil {
			return t.Unix(), nil
		}
	}
	for _, layout := range []string{"15:04:05", "15:04"} {
		if t, err := time.Parse(layout, s); err == nil {
			y, m, d := now.Date()
			return time.Date(y, m, d, t.Hour(), t.Minute(), t.Second(), 0, time.UTC).Unix(), nil
		}
	}
	return 0, fmt.Errorf("cannot parse departure %q; use \"2006-01-02 15:04\" or \"15:04\"", s)
}

// FormatTime formats a planner time as "2006-01-02 15:04".
func FormatTime(t int64) string {
	return time.Unix(t, 0).UTC().Format("2006-01-02 15:04")
}

// FormatClock formats a planner time as "15:04".
func FormatClock(t int64) string {
	return time.Unix(t, 0).UTC().Format("15:04")
}

const daySeconds = 86400

func floorDiv(a, b int64) int64 {
	q := a / b
	if a%b != 0 && (a < 0) != (b < 0) {
		q--
	}
	return q
}

// lowerBoundDep returns the first connection whose time of day is >= tod.
func lowerBoundDep(conns []connection, tod int64) int {
	lo, hi := 0, len(conns)
	for lo < hi {
		mid := (lo + hi) / 2
		if int64(conns[mid].Dep) < tod {
			lo = mid + 1
		} else {
			hi = mid
		}
	}
	return lo
}
