package gtfs

import (
	"bufio"
	"encoding/csv"
	"errors"
	"fmt"
	"io"
	"os"
	"path/filepath"
	"slices"
	"strconv"
	"strings"
)

// Load reads a GTFS feed directory (stops.txt, routes.txt, trips.txt,
// stop_times.txt, and calendar.txt and/or calendar_dates.txt).
//
// Structural problems (missing files or columns) are errors. Problems with
// individual rows or trips (unknown stop, bad time, times going backwards)
// do not stop the load: the trip or row is skipped and noted in Feed.Warnings.
func Load(dir string) (*Feed, error) {
	f := &Feed{StopByID: make(map[string]int32)}

	if err := f.loadStops(filepath.Join(dir, "stops.txt")); err != nil {
		return nil, err
	}
	routeIdx, err := f.loadRoutes(filepath.Join(dir, "routes.txt"))
	if err != nil {
		return nil, err
	}
	svcIdx := make(map[string]int32)
	calOK, err := f.loadCalendar(filepath.Join(dir, "calendar.txt"), svcIdx)
	if err != nil {
		return nil, err
	}
	dateOK, err := f.loadCalendarDates(filepath.Join(dir, "calendar_dates.txt"), svcIdx)
	if err != nil {
		return nil, err
	}
	if !calOK && !dateOK {
		return nil, errors.New("feed has neither calendar.txt nor calendar_dates.txt")
	}
	tripIdx, err := f.loadTrips(filepath.Join(dir, "trips.txt"), routeIdx, svcIdx)
	if err != nil {
		return nil, err
	}
	if err := f.loadStopTimes(filepath.Join(dir, "stop_times.txt"), tripIdx); err != nil {
		return nil, err
	}
	if len(f.Trips) == 0 {
		return nil, errors.New("feed has no usable trips")
	}
	return f, nil
}

// row gives access to one CSV record by column name.
type row struct {
	rec []string
	idx map[string]int
}

func (r row) get(name string) string {
	i, ok := r.idx[name]
	if !ok || i >= len(r.rec) {
		return ""
	}
	return strings.TrimSpace(r.rec[i])
}

// readTable calls fn for each record of a CSV file. A missing file returns
// (false, nil) so callers can decide whether it is optional.
func readTable(path string, required []string, fn func(row) error) (bool, error) {
	file, err := os.Open(path)
	if errors.Is(err, os.ErrNotExist) {
		return false, nil
	}
	if err != nil {
		return false, err
	}
	defer file.Close()

	r := csv.NewReader(bufio.NewReaderSize(file, 1<<20))
	r.ReuseRecord = true
	r.LazyQuotes = true
	r.FieldsPerRecord = -1

	header, err := r.Read()
	if err != nil {
		return false, fmt.Errorf("%s: reading header: %w", path, err)
	}
	idx := make(map[string]int, len(header))
	for i, h := range header {
		h = strings.ToLower(strings.TrimSpace(strings.TrimPrefix(h, "\ufeff")))
		idx[h] = i
	}
	for _, name := range required {
		if _, ok := idx[name]; !ok {
			return false, fmt.Errorf("%s: missing column %q", path, name)
		}
	}
	line := 1
	for {
		rec, err := r.Read()
		if err == io.EOF {
			return true, nil
		}
		line++
		if err != nil {
			return true, fmt.Errorf("%s line %d: %w", path, line, err)
		}
		if err := fn(row{rec: rec, idx: idx}); err != nil {
			return true, fmt.Errorf("%s line %d: %w", path, line, err)
		}
	}
}

func (f *Feed) loadStops(path string) error {
	_, err := readTable(path, []string{"stop_id", "stop_name"}, func(r row) error {
		id := r.get("stop_id")
		if id == "" {
			f.warnf("stops.txt: row with empty stop_id skipped")
			return nil
		}
		if _, dup := f.StopByID[id]; dup {
			f.warnf("stops.txt: duplicate stop_id %q skipped", id)
			return nil
		}
		lat, _ := strconv.ParseFloat(r.get("stop_lat"), 64)
		lon, _ := strconv.ParseFloat(r.get("stop_lon"), 64)
		f.StopByID[id] = int32(len(f.Stops))
		f.Stops = append(f.Stops, Stop{ID: id, Name: r.get("stop_name"), Lat: lat, Lon: lon})
		return nil
	})
	if err != nil {
		return err
	}
	if len(f.Stops) == 0 {
		return fmt.Errorf("%s: no stops", path)
	}
	return nil
}

func (f *Feed) loadRoutes(path string) (map[string]int32, error) {
	idx := make(map[string]int32)
	ok, err := readTable(path, []string{"route_id"}, func(r row) error {
		id := r.get("route_id")
		if _, dup := idx[id]; dup {
			f.warnf("routes.txt: duplicate route_id %q skipped", id)
			return nil
		}
		idx[id] = int32(len(f.Routes))
		f.Routes = append(f.Routes, Route{ID: id, ShortName: r.get("route_short_name"), LongName: r.get("route_long_name")})
		return nil
	})
	if err != nil {
		return nil, err
	}
	if !ok {
		return nil, fmt.Errorf("%s: file not found", path)
	}
	return idx, nil
}

func (f *Feed) serviceFor(id string, svcIdx map[string]int32) int32 {
	if i, ok := svcIdx[id]; ok {
		return i
	}
	i := int32(len(f.Services))
	svcIdx[id] = i
	f.Services = append(f.Services, Service{ID: id, Added: map[int32]bool{}, Removed: map[int32]bool{}})
	return i
}

func (f *Feed) loadCalendar(path string, svcIdx map[string]int32) (bool, error) {
	days := []string{"monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"}
	req := append([]string{"service_id", "start_date", "end_date"}, days...)
	return readTable(path, req, func(r row) error {
		s := &f.Services[f.serviceFor(r.get("service_id"), svcIdx)]
		for i, d := range days {
			s.Weekly[i] = r.get(d) == "1"
		}
		var err error
		if s.Start, err = optionalDate(r.get("start_date")); err != nil {
			return err
		}
		if s.End, err = optionalDate(r.get("end_date")); err != nil {
			return err
		}
		return nil
	})
}

func (f *Feed) loadCalendarDates(path string, svcIdx map[string]int32) (bool, error) {
	return readTable(path, []string{"service_id", "date", "exception_type"}, func(r row) error {
		s := &f.Services[f.serviceFor(r.get("service_id"), svcIdx)]
		d, err := ParseDate(r.get("date"))
		if err != nil {
			return err
		}
		switch r.get("exception_type") {
		case "1":
			s.Added[d] = true
		case "2":
			s.Removed[d] = true
		default:
			f.warnf("calendar_dates.txt: bad exception_type for service %q", s.ID)
		}
		return nil
	})
}

func optionalDate(s string) (int32, error) {
	if s == "" {
		return 0, nil
	}
	return ParseDate(s)
}

func (f *Feed) loadTrips(path string, routeIdx map[string]int32, svcIdx map[string]int32) (map[string]int32, error) {
	tripIdx := make(map[string]int32)
	ok, err := readTable(path, []string{"route_id", "service_id", "trip_id"}, func(r row) error {
		id := r.get("trip_id")
		if _, dup := tripIdx[id]; dup {
			f.warnf("trips.txt: duplicate trip_id %q skipped", id)
			return nil
		}
		route, okR := routeIdx[r.get("route_id")]
		if !okR {
			f.warnf("trips.txt: trip %q uses unknown route %q", id, r.get("route_id"))
			return nil
		}
		svc, okS := svcIdx[r.get("service_id")]
		if !okS {
			f.warnf("trips.txt: trip %q uses unknown service %q", id, r.get("service_id"))
			return nil
		}
		tripIdx[id] = int32(len(f.Trips))
		f.Trips = append(f.Trips, Trip{ID: id, Route: route, Service: svc})
		return nil
	})
	if err != nil {
		return nil, err
	}
	if !ok {
		return nil, fmt.Errorf("%s: file not found", path)
	}
	return tripIdx, nil
}

type rawStop struct {
	seq  int32
	stop int32
	arr  int32 // -1 if not given
	dep  int32 // -1 if not given
}

func (f *Feed) loadStopTimes(path string, tripIdx map[string]int32) error {
	raw := make([][]rawStop, len(f.Trips))
	bad := make([]bool, len(f.Trips))
	ok, err := readTable(path, []string{"trip_id", "stop_id", "stop_sequence"}, func(r row) error {
		ti, okT := tripIdx[r.get("trip_id")]
		if !okT {
			return nil // trip was already skipped (or unknown); nothing to do
		}
		seq, err := strconv.Atoi(r.get("stop_sequence"))
		if err != nil {
			return fmt.Errorf("bad stop_sequence %q", r.get("stop_sequence"))
		}
		si, okS := f.StopByID[r.get("stop_id")]
		if !okS {
			bad[ti] = true
			return nil
		}
		arr, errA := parseClock(r.get("arrival_time"))
		dep, errD := parseClock(r.get("departure_time"))
		if errA != nil || errD != nil {
			bad[ti] = true
			return nil
		}
		raw[ti] = append(raw[ti], rawStop{seq: int32(seq), stop: si, arr: arr, dep: dep})
		return nil
	})
	if err != nil {
		return err
	}
	if !ok {
		return fmt.Errorf("%s: file not found", path)
	}

	kept := f.Trips[:0]
	for ti := range f.Trips {
		t := f.Trips[ti]
		if bad[ti] {
			f.warnf("trip %q skipped: unknown stop or bad time", t.ID)
			continue
		}
		stops, arr, dep, err := buildTimes(raw[ti])
		if err != nil {
			f.warnf("trip %q skipped: %v", t.ID, err)
			continue
		}
		t.Stops, t.Arr, t.Dep = stops, arr, dep
		kept = append(kept, t)
	}
	f.Trips = kept
	return nil
}

// parseClock parses "HH:MM:SS" (hours may be 24 or more). Empty gives -1.
func parseClock(s string) (int32, error) {
	if s == "" {
		return -1, nil
	}
	parts := strings.Split(s, ":")
	if len(parts) < 2 || len(parts) > 3 {
		return 0, fmt.Errorf("bad time %q", s)
	}
	var v [3]int
	for i, p := range parts {
		n, err := strconv.Atoi(p)
		if err != nil || n < 0 {
			return 0, fmt.Errorf("bad time %q", s)
		}
		v[i] = n
	}
	if v[1] > 59 || v[2] > 59 {
		return 0, fmt.Errorf("bad time %q", s)
	}
	return int32(v[0]*3600 + v[1]*60 + v[2]), nil
}

// buildTimes orders a trip's stop_times, fills in missing times by
// interpolation, and checks that time never goes backwards.
func buildTimes(entries []rawStop) (stops, arr, dep []int32, err error) {
	n := len(entries)
	if n < 2 {
		return nil, nil, nil, errors.New("fewer than two stops")
	}
	slices.SortStableFunc(entries, func(a, b rawStop) int { return int(a.seq) - int(b.seq) })

	known := make([]bool, n)
	val := make([]int64, n)
	for i, e := range entries {
		switch {
		case e.dep >= 0:
			known[i], val[i] = true, int64(e.dep)
		case e.arr >= 0:
			known[i], val[i] = true, int64(e.arr)
		}
	}
	if !known[0] || !known[n-1] {
		return nil, nil, nil, errors.New("first or last stop has no time")
	}
	prev := 0
	for i := 1; i < n; i++ {
		if !known[i] {
			continue
		}
		for k := prev + 1; k < i; k++ {
			val[k] = val[prev] + (val[i]-val[prev])*int64(k-prev)/int64(i-prev)
		}
		prev = i
	}

	stops = make([]int32, n)
	arr = make([]int32, n)
	dep = make([]int32, n)
	for i, e := range entries {
		a, d := int64(e.arr), int64(e.dep)
		if e.arr < 0 {
			a = val[i]
		}
		if e.dep < 0 {
			d = val[i]
		}
		if a > d && e.dep >= 0 {
			return nil, nil, nil, errors.New("arrival after departure")
		}
		stops[i], arr[i], dep[i] = e.stop, int32(a), int32(d)
		if i > 0 && (arr[i] < dep[i-1]) {
			return nil, nil, nil, errors.New("times go backwards")
		}
		if arr[i] > dep[i] {
			return nil, nil, nil, errors.New("times go backwards")
		}
	}
	return stops, arr, dep, nil
}
