// Package gtfs holds the bus network model and loads it from GTFS feeds.
//
// Times are seconds since midnight of a service day. They may exceed 86400
// (e.g. 25:10:00 = 90600) for trips that run past midnight.
package gtfs

import (
	"fmt"
	"strings"
	"time"
)

// Stop is a place where buses stop.
type Stop struct {
	ID   string
	Name string
	Lat  float64
	Lon  float64
}

// Route is a bus line.
type Route struct {
	ID        string
	ShortName string
	LongName  string
}

// Trip is one bus run: an ordered list of stops with arrival and departure
// times at each. Stops[i] is reached at Arr[i] and left at Dep[i].
// Arr and Dep are seconds since midnight of the trip's service day.
type Trip struct {
	ID      string
	Route   int32
	Service int32
	Stops   []int32
	Arr     []int32
	Dep     []int32
}

// Service is a set of dates on which trips run (GTFS calendar + calendar_dates).
type Service struct {
	ID string
	// Weekly[0] is Monday ... Weekly[6] is Sunday.
	Weekly [7]bool
	// Start and End are inclusive YYYYMMDD bounds. 0 means unbounded.
	Start, End int32
	// Added and Removed hold YYYYMMDD exceptions.
	Added, Removed map[int32]bool
}

// Feed is an in-memory bus network.
type Feed struct {
	Stops    []Stop
	StopByID map[string]int32
	Routes   []Route
	Trips    []Trip
	Services []Service

	// Warnings lists data problems that were skipped while loading.
	Warnings  []string
	warnTrunc bool
}

const maxWarnings = 50

func (f *Feed) warnf(format string, args ...any) {
	if len(f.Warnings) < maxWarnings {
		f.Warnings = append(f.Warnings, fmt.Sprintf(format, args...))
	} else if !f.warnTrunc {
		f.warnTrunc = true
		f.Warnings = append(f.Warnings, "further warnings suppressed")
	}
}

// ActiveServices reports, for each service index, whether it runs on the
// given YYYYMMDD date.
func (f *Feed) ActiveServices(date int32) []bool {
	t := time.Date(int(date/10000), time.Month(date/100%100), int(date%100), 0, 0, 0, 0, time.UTC)
	wd := (int(t.Weekday()) + 6) % 7 // Monday = 0
	out := make([]bool, len(f.Services))
	for i := range f.Services {
		s := &f.Services[i]
		active := s.Weekly[wd]
		if s.Start != 0 && date < s.Start {
			active = false
		}
		if s.End != 0 && date > s.End {
			active = false
		}
		if s.Added[date] {
			active = true
		}
		if s.Removed[date] {
			active = false
		}
		out[i] = active
	}
	return out
}

// FindStop resolves a user query to a stop index. It accepts a stop ID, an
// exact name (case-insensitive), or a unique part of a name. Ambiguous or
// unknown queries return an error that says what matched.
func (f *Feed) FindStop(query string) (int32, error) {
	q := strings.TrimSpace(query)
	if i, ok := f.StopByID[q]; ok {
		return i, nil
	}
	lq := strings.ToLower(q)
	if lq == "" {
		return -1, fmt.Errorf("empty stop name")
	}
	var exact, partial []int32
	for i := range f.Stops {
		name := strings.ToLower(f.Stops[i].Name)
		if name == lq {
			exact = append(exact, int32(i))
		} else if strings.Contains(name, lq) {
			partial = append(partial, int32(i))
		}
	}
	matches := exact
	if len(matches) == 0 {
		matches = partial
	}
	switch len(matches) {
	case 0:
		return -1, fmt.Errorf("no stop matches %q", query)
	case 1:
		return matches[0], nil
	default:
		var parts []string
		for i, m := range matches {
			if i == 8 {
				parts = append(parts, fmt.Sprintf("... and %d more", len(matches)-8))
				break
			}
			parts = append(parts, fmt.Sprintf("%q (id %s)", f.Stops[m].Name, f.Stops[m].ID))
		}
		return -1, fmt.Errorf("%q is ambiguous, it matches %d stops: %s", query, len(matches), strings.Join(parts, ", "))
	}
}

// RouteLabel returns a short human-readable name for the route of a trip.
func (f *Feed) RouteLabel(trip int32) string {
	r := f.Routes[f.Trips[trip].Route]
	switch {
	case r.ShortName != "" && r.LongName != "":
		return r.ShortName + " " + r.LongName
	case r.ShortName != "":
		return r.ShortName
	case r.LongName != "":
		return r.LongName
	default:
		return r.ID
	}
}

// ParseDate parses a YYYYMMDD or YYYY-MM-DD date into the YYYYMMDD form.
func ParseDate(s string) (int32, error) {
	s = strings.ReplaceAll(strings.TrimSpace(s), "-", "")
	var d int32
	if len(s) != 8 {
		return 0, fmt.Errorf("date %q must look like 2026-12-01", s)
	}
	if _, err := fmt.Sscanf(s, "%d", &d); err != nil {
		return 0, fmt.Errorf("date %q must look like 2026-12-01", s)
	}
	y, m, dd := int(d/10000), int(d/100%100), int(d%100)
	t := time.Date(y, time.Month(m), dd, 0, 0, 0, 0, time.UTC)
	if t.Year() != y || int(t.Month()) != m || t.Day() != dd {
		return 0, fmt.Errorf("date %q is not a valid calendar date", s)
	}
	return d, nil
}

// DayFromDate returns days since 1970-01-01 for a YYYYMMDD date.
func DayFromDate(date int32) int64 {
	t := time.Date(int(date/10000), time.Month(date/100%100), int(date%100), 0, 0, 0, 0, time.UTC)
	return t.Unix() / 86400
}

// DateFromDay is the inverse of DayFromDate.
func DateFromDay(day int64) int32 {
	t := time.Unix(day*86400, 0).UTC()
	return int32(t.Year()*10000 + int(t.Month())*100 + t.Day())
}
