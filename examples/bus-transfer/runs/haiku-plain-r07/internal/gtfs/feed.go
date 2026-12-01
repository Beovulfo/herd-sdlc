package gtfs

import (
	"errors"
	"fmt"
	"sort"
	"strconv"
	"time"
)

// Route is a line as listed in routes.txt.
type Route struct {
	ShortName string
	LongName  string
}

// Trip is one scheduled vehicle run. Its stops are
// Feed.StopSeq/Arr/Dep[First : First+N], in stop order.
type Trip struct {
	ID      string
	Route   int32
	Service int32
	First   int32
	N       int32
}

// Frequency describes headway-based service: the trip's stop times act as a
// template that is repeated every Headway seconds between Start and End.
type Frequency struct {
	Start, End, Headway int32
}

// Service is a GTFS service: the days it runs plus per-date exceptions.
type Service struct {
	ID          string
	HasCalendar bool
	Days        [7]bool        // Monday=0 .. Sunday=6
	Start, End  int32          // YYYYMMDD, inclusive
	Exceptions  map[int32]int8 // 1 = added on this date, 2 = removed
}

// RunsOn reports whether the service operates on the given date.
func (s *Service) RunsOn(date int32) bool {
	if e, ok := s.Exceptions[date]; ok {
		return e == 1
	}
	return s.HasCalendar && s.Days[Weekday(date)] && date >= s.Start && date <= s.End
}

// Feed is a loaded timetable. All stops and times are int32 indices/seconds
// so that very large networks stay compact.
type Feed struct {
	Location    *time.Location
	StopIDs     []string
	StopNames   []string
	StopIndex   map[string]int32
	Routes      []Route
	Trips       []Trip
	StopSeq     []int32 // stop index of each stop time
	Arr, Dep    []int32 // seconds after the service-day start
	Services    []Service
	Frequencies map[int32][]Frequency // keyed by trip index
}

// NumStops returns the number of stops in the feed.
func (f *Feed) NumStops() int { return len(f.StopIDs) }

// Report summarises a load, including data problems that were tolerated.
type Report struct {
	Stops, Routes, Trips, StopTimes int
	SkippedTrips                    int
	ClampedTimes                    int
	WarningCount                    int
	Warnings                        []string // first few warnings
}

const maxWarnings = 20

type stopRow struct {
	seq, stop, arr, dep int32
}

// Load reads a GTFS feed directory. Required files: routes.txt, stops.txt,
// trips.txt, stop_times.txt. Optional: agency.txt, calendar.txt,
// calendar_dates.txt, frequencies.txt. Recoverable problems (unknown stops,
// malformed rows, trips without usable times) are reported, not fatal.
func Load(dir string) (*Feed, *Report, error) {
	f := &Feed{
		Location:    time.UTC,
		StopIndex:   map[string]int32{},
		Frequencies: map[int32][]Frequency{},
	}
	rep := &Report{}
	warn := func(format string, args ...any) {
		rep.WarningCount++
		if len(rep.Warnings) < maxWarnings {
			rep.Warnings = append(rep.Warnings, fmt.Sprintf(format, args...))
		}
	}

	sawAgency := false
	if err := readTable(dir, "agency.txt", false, func(t *table) error {
		if sawAgency {
			return nil
		}
		sawAgency = true
		if tz := t.get("agency_timezone"); tz != "" {
			loc, err := time.LoadLocation(tz)
			if err != nil {
				return fmt.Errorf("agency_timezone %q: %w", tz, err)
			}
			f.Location = loc
		}
		return nil
	}); err != nil {
		return nil, nil, err
	}
	if !sawAgency {
		warn("agency.txt missing or empty: times are read in UTC")
	}

	routeIdx := map[string]int32{}
	if err := readTable(dir, "routes.txt", true, func(t *table) error {
		routeIdx[t.get("route_id")] = int32(len(f.Routes))
		f.Routes = append(f.Routes, Route{
			ShortName: t.get("route_short_name"),
			LongName:  t.get("route_long_name"),
		})
		return nil
	}); err != nil {
		return nil, nil, err
	}

	if err := readTable(dir, "stops.txt", true, func(t *table) error {
		if t.get("location_type") == "1" { // stations carry no stop times
			return nil
		}
		id := t.get("stop_id")
		if id == "" {
			return errors.New("empty stop_id")
		}
		if _, dup := f.StopIndex[id]; dup {
			warn("duplicate stop_id %q ignored", id)
			return nil
		}
		f.StopIndex[id] = int32(len(f.StopIDs))
		f.StopIDs = append(f.StopIDs, id)
		f.StopNames = append(f.StopNames, t.get("stop_name"))
		return nil
	}); err != nil {
		return nil, nil, err
	}

	serviceIdx := map[string]int32{}
	service := func(id string) int32 {
		if i, ok := serviceIdx[id]; ok {
			return i
		}
		i := int32(len(f.Services))
		serviceIdx[id] = i
		f.Services = append(f.Services, Service{ID: id, Exceptions: map[int32]int8{}})
		return i
	}
	dayCols := [7]string{"monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"}
	if err := readTable(dir, "calendar.txt", false, func(t *table) error {
		s := &f.Services[service(t.get("service_id"))]
		for d, col := range dayCols {
			s.Days[d] = t.get(col) == "1"
		}
		start, err := ParseDate(t.get("start_date"))
		if err != nil {
			return err
		}
		end, err := ParseDate(t.get("end_date"))
		if err != nil {
			return err
		}
		s.Start, s.End, s.HasCalendar = start, end, true
		return nil
	}); err != nil {
		return nil, nil, err
	}
	if err := readTable(dir, "calendar_dates.txt", false, func(t *table) error {
		i := service(t.get("service_id"))
		date, err := ParseDate(t.get("date"))
		if err != nil {
			return err
		}
		switch t.get("exception_type") {
		case "1":
			f.Services[i].Exceptions[date] = 1
		case "2":
			f.Services[i].Exceptions[date] = 2
		default:
			return fmt.Errorf("bad exception_type %q", t.get("exception_type"))
		}
		return nil
	}); err != nil {
		return nil, nil, err
	}

	tripIdx := map[string]int32{}
	if err := readTable(dir, "trips.txt", true, func(t *table) error {
		id := t.get("trip_id")
		r, ok := routeIdx[t.get("route_id")]
		if !ok {
			warn("trip %q: unknown route_id %q, trip ignored", id, t.get("route_id"))
			return nil
		}
		if _, dup := tripIdx[id]; dup {
			warn("duplicate trip_id %q ignored", id)
			return nil
		}
		tripIdx[id] = int32(len(f.Trips))
		f.Trips = append(f.Trips, Trip{ID: id, Route: r, Service: service(t.get("service_id"))})
		return nil
	}); err != nil {
		return nil, nil, err
	}

	rows := make([][]stopRow, len(f.Trips))
	bad := make([]bool, len(f.Trips))
	if err := readTable(dir, "stop_times.txt", true, func(t *table) error {
		ti, ok := tripIdx[t.get("trip_id")]
		if !ok {
			return nil // trip was ignored or is unknown; already reported
		}
		si, ok := f.StopIndex[t.get("stop_id")]
		if !ok {
			bad[ti] = true
			warn("trip %q uses unknown stop %q", f.Trips[ti].ID, t.get("stop_id"))
			return nil
		}
		seq, err := strconv.Atoi(t.get("stop_sequence"))
		if err != nil {
			bad[ti] = true
			warn("trip %q: bad stop_sequence %q", f.Trips[ti].ID, t.get("stop_sequence"))
			return nil
		}
		arr, err := ParseClock(t.get("arrival_time"))
		if err != nil {
			bad[ti] = true
			warn("trip %q: %v", f.Trips[ti].ID, err)
			return nil
		}
		dep, err := ParseClock(t.get("departure_time"))
		if err != nil {
			bad[ti] = true
			warn("trip %q: %v", f.Trips[ti].ID, err)
			return nil
		}
		rows[ti] = append(rows[ti], stopRow{seq: int32(seq), stop: si, arr: arr, dep: dep})
		rep.StopTimes++
		return nil
	}); err != nil {
		return nil, nil, err
	}

	for ti := range f.Trips {
		rs := rows[ti]
		rows[ti] = nil
		if bad[ti] || len(rs) == 0 {
			rep.SkippedTrips++
			if len(rs) == 0 && !bad[ti] {
				warn("trip %q has no stop_times, skipped", f.Trips[ti].ID)
			}
			continue
		}
		clamped, err := fillTimes(rs)
		if err != nil {
			rep.SkippedTrips++
			warn("trip %q skipped: %v", f.Trips[ti].ID, err)
			continue
		}
		rep.ClampedTimes += clamped
		trip := &f.Trips[ti]
		trip.First = int32(len(f.StopSeq))
		trip.N = int32(len(rs))
		for _, r := range rs {
			f.StopSeq = append(f.StopSeq, r.stop)
			f.Arr = append(f.Arr, r.arr)
			f.Dep = append(f.Dep, r.dep)
		}
	}

	if err := readTable(dir, "frequencies.txt", false, func(t *table) error {
		ti, ok := tripIdx[t.get("trip_id")]
		if !ok {
			return nil
		}
		start, err1 := ParseClock(t.get("start_time"))
		end, err2 := ParseClock(t.get("end_time"))
		headway, err3 := strconv.Atoi(t.get("headway_secs"))
		if err1 != nil || err2 != nil || err3 != nil || start == NoTime || end == NoTime || end <= start || headway <= 0 {
			warn("frequencies: bad row for trip %q ignored", f.Trips[ti].ID)
			return nil
		}
		f.Frequencies[ti] = append(f.Frequencies[ti], Frequency{Start: start, End: end, Headway: int32(headway)})
		return nil
	}); err != nil {
		return nil, nil, err
	}

	rep.Stops = len(f.StopIDs)
	rep.Routes = len(f.Routes)
	for _, t := range f.Trips {
		if t.N >= 2 {
			rep.Trips++
		}
	}
	return f, rep, nil
}

// fillTimes completes the stop times of one trip. A stop with only one of
// the two times gets the other; untimed intermediate stops are interpolated
// by stop count. Times are then made monotone. It returns how many times had
// to be moved later to achieve that.
func fillTimes(rs []stopRow) (int, error) {
	if len(rs) < 2 {
		return 0, errors.New("fewer than two stops")
	}
	sort.SliceStable(rs, func(i, j int) bool { return rs[i].seq < rs[j].seq })
	for i := range rs {
		if rs[i].arr == NoTime {
			rs[i].arr = rs[i].dep
		}
		if rs[i].dep == NoTime {
			rs[i].dep = rs[i].arr
		}
	}
	last := len(rs) - 1
	if rs[0].dep == NoTime || rs[last].arr == NoTime {
		return 0, errors.New("first and last stops need a time")
	}
	prev := 0
	for i := 1; i <= last; i++ {
		if rs[i].arr == NoTime {
			continue
		}
		if i-prev > 1 {
			a, b := rs[prev].dep, rs[i].arr
			steps := int32(i - prev)
			for k := prev + 1; k < i; k++ {
				v := a + (b-a)*int32(k-prev)/steps
				rs[k].arr, rs[k].dep = v, v
			}
		}
		prev = i
	}
	clamped := 0
	for i := 1; i <= last; i++ {
		if rs[i].arr < rs[i-1].dep {
			rs[i].arr = rs[i-1].dep
			clamped++
		}
		if rs[i].dep < rs[i].arr {
			rs[i].dep = rs[i].arr
		}
	}
	return clamped, nil
}
