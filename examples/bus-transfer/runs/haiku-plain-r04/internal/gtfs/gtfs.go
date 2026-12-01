// Package gtfs reads a static GTFS feed (the usual text files of a bus
// network export) into memory.
//
// Required: stops.txt, trips.txt, stop_times.txt.
// Optional: routes.txt, calendar.txt, calendar_dates.txt, frequencies.txt.
//
// Times are kept as seconds after midnight of the service day. Values above
// 86400 are trips that run after midnight, as GTFS allows.
package gtfs

import (
	"bufio"
	"encoding/csv"
	"errors"
	"fmt"
	"io"
	"os"
	"path/filepath"
	"sort"
	"strconv"
	"strings"
	"time"
)

// NoTime marks an empty arrival or departure time in stop_times.txt.
const NoTime int32 = -1

// Stop is a stop as listed in stops.txt.
type Stop struct {
	ID   string
	Name string
}

// Route holds the display names of a route.
type Route struct {
	ShortName string
	LongName  string
}

// StopTime is one call of a trip at one of its stops.
type StopTime struct {
	Stop      int32 // index into Feed.Stops
	Arr, Dep  int32 // seconds after service-day midnight; may exceed 86400
	CanBoard  bool  // false when pickup_type is 1 (no pickup here)
	CanAlight bool  // false when drop_off_type is 1 (no drop-off here)
}

// Trip is one run of a route. Frequency-based trips are expanded into one
// Trip per run, so a Trip always has concrete times.
type Trip struct {
	ID        string
	RouteID   string
	ServiceID string
	Headsign  string
	Times     []StopTime
}

// Service says on which dates a service_id runs (calendar.txt plus
// calendar_dates.txt exceptions).
type Service struct {
	weekly     [7]bool // indexed by time.Weekday
	hasCal     bool
	start, end int          // yyyymmdd, inclusive
	exceptions map[int]bool // yyyymmdd -> true (added) or false (removed)
}

// EveryDay returns a service that runs on every date. It is mainly useful for tests.
func EveryDay() *Service {
	s := &Service{hasCal: true, start: 0, end: 99991231, exceptions: map[int]bool{}}
	for i := range s.weekly {
		s.weekly[i] = true
	}
	return s
}

// Active reports whether the service runs on day, given as yyyymmdd.
// A nil service never runs.
func (s *Service) Active(day int) bool {
	if s == nil {
		return false
	}
	if added, ok := s.exceptions[day]; ok {
		return added
	}
	if !s.hasCal || day < s.start || day > s.end {
		return false
	}
	t := time.Date(day/10000, time.Month((day/100)%100), day%100, 12, 0, 0, 0, time.UTC)
	return s.weekly[t.Weekday()]
}

// Feed is a loaded GTFS feed.
type Feed struct {
	Stops    []Stop
	Routes   map[string]Route
	Trips    []Trip
	Services map[string]*Service
}

// Load reads the GTFS text files in dir.
func Load(dir string) (*Feed, error) {
	f := &Feed{Routes: map[string]Route{}, Services: map[string]*Service{}}
	stopIdx := map[string]int32{}

	if err := readFile(dir, "stops.txt", true, func(r row) error {
		id := r.get("stop_id")
		if id == "" {
			return errors.New("empty stop_id")
		}
		if _, dup := stopIdx[id]; dup {
			return fmt.Errorf("duplicate stop_id %q", id)
		}
		stopIdx[id] = int32(len(f.Stops))
		f.Stops = append(f.Stops, Stop{ID: id, Name: r.get("stop_name")})
		return nil
	}); err != nil {
		return nil, err
	}

	if err := readFile(dir, "routes.txt", false, func(r row) error {
		f.Routes[r.get("route_id")] = Route{ShortName: r.get("route_short_name"), LongName: r.get("route_long_name")}
		return nil
	}); err != nil {
		return nil, err
	}

	tripIdx := map[string]int{}
	if err := readFile(dir, "trips.txt", true, func(r row) error {
		id := r.get("trip_id")
		if _, dup := tripIdx[id]; dup {
			return fmt.Errorf("duplicate trip_id %q", id)
		}
		tripIdx[id] = len(f.Trips)
		f.Trips = append(f.Trips, Trip{ID: id, RouteID: r.get("route_id"), ServiceID: r.get("service_id"), Headsign: r.get("trip_headsign")})
		return nil
	}); err != nil {
		return nil, err
	}

	type rawStop struct {
		seq int
		st  StopTime
	}
	raw := make([][]rawStop, len(f.Trips))
	if err := readFile(dir, "stop_times.txt", true, func(r row) error {
		ti, ok := tripIdx[r.get("trip_id")]
		if !ok {
			return fmt.Errorf("unknown trip_id %q", r.get("trip_id"))
		}
		si, ok := stopIdx[r.get("stop_id")]
		if !ok {
			return fmt.Errorf("unknown stop_id %q", r.get("stop_id"))
		}
		seq, err := strconv.Atoi(r.get("stop_sequence"))
		if err != nil {
			return fmt.Errorf("bad stop_sequence: %w", err)
		}
		arr, err := ParseTime(r.get("arrival_time"))
		if err != nil {
			return err
		}
		dep, err := ParseTime(r.get("departure_time"))
		if err != nil {
			return err
		}
		raw[ti] = append(raw[ti], rawStop{seq, StopTime{
			Stop:      si,
			Arr:       arr,
			Dep:       dep,
			CanBoard:  r.get("pickup_type") != "1",
			CanAlight: r.get("drop_off_type") != "1",
		}})
		return nil
	}); err != nil {
		return nil, err
	}

	trips := make([]Trip, 0, len(f.Trips))
	for ti, t := range f.Trips {
		rows := raw[ti]
		if len(rows) == 0 {
			continue // a trip without stops cannot carry anyone
		}
		sort.SliceStable(rows, func(a, b int) bool { return rows[a].seq < rows[b].seq })
		times := make([]StopTime, len(rows))
		for i := range rows {
			times[i] = rows[i].st
		}
		if err := fillTimes(times); err != nil {
			return nil, fmt.Errorf("trip %q: %w", t.ID, err)
		}
		t.Times = times
		trips = append(trips, t)
	}
	f.Trips = trips

	if err := readFile(dir, "calendar.txt", false, func(r row) error {
		s := f.service(r.get("service_id"))
		s.hasCal = true
		for i, name := range []string{"sunday", "monday", "tuesday", "wednesday", "thursday", "friday", "saturday"} {
			s.weekly[i] = r.get(name) == "1"
		}
		start, err := parseDate(r.get("start_date"))
		if err != nil {
			return err
		}
		end, err := parseDate(r.get("end_date"))
		if err != nil {
			return err
		}
		s.start, s.end = start, end
		return nil
	}); err != nil {
		return nil, err
	}

	if err := readFile(dir, "calendar_dates.txt", false, func(r row) error {
		s := f.service(r.get("service_id"))
		day, err := parseDate(r.get("date"))
		if err != nil {
			return err
		}
		switch r.get("exception_type") {
		case "1":
			s.exceptions[day] = true
		case "2":
			s.exceptions[day] = false
		default:
			return fmt.Errorf("bad exception_type %q", r.get("exception_type"))
		}
		return nil
	}); err != nil {
		return nil, err
	}

	freqs := map[string][]headway{}
	if err := readFile(dir, "frequencies.txt", false, func(r row) error {
		start, err := ParseTime(r.get("start_time"))
		if err != nil {
			return err
		}
		end, err := ParseTime(r.get("end_time"))
		if err != nil {
			return err
		}
		every, err := strconv.Atoi(r.get("headway_secs"))
		if err != nil {
			return fmt.Errorf("bad headway_secs: %w", err)
		}
		if start == NoTime || end == NoTime || every <= 0 || end <= start {
			return errors.New("frequency needs start < end and a positive headway")
		}
		id := r.get("trip_id")
		freqs[id] = append(freqs[id], headway{start, end, int32(every)})
		return nil
	}); err != nil {
		return nil, err
	}
	f.Trips = expandFrequencies(f.Trips, freqs)
	return f, nil
}

// service returns the service with the given id, creating an empty one if needed.
func (f *Feed) service(id string) *Service {
	s := f.Services[id]
	if s == nil {
		s = &Service{exceptions: map[int]bool{}}
		f.Services[id] = s
	}
	return s
}

type headway struct {
	start, end, every int32
}

// expandFrequencies replaces each trip that has frequencies.txt rows by one
// trip per run. The template trip itself is dropped, as GTFS prescribes.
func expandFrequencies(trips []Trip, freqs map[string][]headway) []Trip {
	if len(freqs) == 0 {
		return trips
	}
	var out []Trip
	for _, t := range trips {
		hs, ok := freqs[t.ID]
		if !ok {
			out = append(out, t)
			continue
		}
		base := t.Times[0].Dep
		for _, h := range hs {
			for start := h.start; start < h.end; start += h.every {
				shift := start - base
				times := make([]StopTime, len(t.Times))
				for i, st := range t.Times {
					st.Arr += shift
					st.Dep += shift
					times[i] = st
				}
				out = append(out, Trip{
					ID:        fmt.Sprintf("%s@%d", t.ID, start),
					RouteID:   t.RouteID,
					ServiceID: t.ServiceID,
					Headsign:  t.Headsign,
					Times:     times,
				})
			}
		}
	}
	return out
}

// fillTimes gives a stop with only one of arrival/departure the other value,
// and a stop with neither the previous stop's departure.
func fillTimes(times []StopTime) error {
	for i := range times {
		st := &times[i]
		if st.Arr == NoTime {
			st.Arr = st.Dep
		}
		if st.Dep == NoTime {
			st.Dep = st.Arr
		}
		if st.Arr == NoTime {
			if i == 0 {
				return errors.New("first stop has no time")
			}
			st.Arr = times[i-1].Dep
			st.Dep = st.Arr
		}
	}
	return nil
}

// ParseTime parses "HH:MM:SS" or "HH:MM" into seconds after midnight. Hours
// may exceed 23. An empty string gives NoTime.
func ParseTime(s string) (int32, error) {
	s = strings.TrimSpace(s)
	if s == "" {
		return NoTime, nil
	}
	parts := strings.Split(s, ":")
	if len(parts) < 2 || len(parts) > 3 {
		return 0, fmt.Errorf("bad time %q (want HH:MM:SS)", s)
	}
	var v [3]int
	for i, p := range parts {
		n, err := strconv.Atoi(p)
		if err != nil || n < 0 {
			return 0, fmt.Errorf("bad time %q (want HH:MM:SS)", s)
		}
		v[i] = n
	}
	if v[1] > 59 || v[2] > 59 {
		return 0, fmt.Errorf("bad time %q (minutes and seconds must be below 60)", s)
	}
	return int32(v[0]*3600 + v[1]*60 + v[2]), nil
}

func parseDate(s string) (int, error) {
	if len(s) != 8 {
		return 0, fmt.Errorf("bad date %q (want YYYYMMDD)", s)
	}
	n, err := strconv.Atoi(s)
	if err != nil {
		return 0, fmt.Errorf("bad date %q (want YYYYMMDD)", s)
	}
	return n, nil
}

// row is one CSV record, with columns addressed by header name.
type row struct {
	idx  map[string]int
	rec  []string
	line int
}

func (r row) get(name string) string {
	i, ok := r.idx[name]
	if !ok || i >= len(r.rec) {
		return ""
	}
	return strings.TrimSpace(r.rec[i])
}

// readFile calls fn for every record of dir/name. A missing optional file is skipped.
func readFile(dir, name string, required bool, fn func(row) error) error {
	file, err := os.Open(filepath.Join(dir, name))
	if errors.Is(err, os.ErrNotExist) && !required {
		return nil
	}
	if err != nil {
		return err
	}
	defer file.Close()

	r := csv.NewReader(bufio.NewReaderSize(file, 1<<20))
	r.FieldsPerRecord = -1
	r.ReuseRecord = true
	header, err := r.Read()
	if err != nil {
		return fmt.Errorf("%s: reading header: %w", name, err)
	}
	idx := make(map[string]int, len(header))
	for i, h := range header {
		idx[strings.TrimSpace(strings.TrimPrefix(h, "\ufeff"))] = i
	}
	for {
		rec, err := r.Read()
		if err == io.EOF {
			return nil
		}
		if err != nil {
			return fmt.Errorf("%s: %w", name, err)
		}
		line, _ := r.FieldPos(0)
		if err := fn(row{idx: idx, rec: rec, line: line}); err != nil {
			return fmt.Errorf("%s line %d: %w", name, line, err)
		}
	}
}
