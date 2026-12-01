package busplan

import (
	"archive/zip"
	"bufio"
	"cmp"
	"encoding/csv"
	"errors"
	"fmt"
	"io"
	"io/fs"
	"os"
	"path"
	"path/filepath"
	"slices"
	"strconv"
	"strings"
	"time"
)

// This file reads GTFS (General Transit Feed Specification) feeds, given as a
// directory or a .zip file. Only the files needed for routing are used:
// stops, routes, trips, stop_times, calendar, calendar_dates and transfers.

var errMissingFile = errors.New("file not present in feed")

// opener returns a reader for a named file of the feed.
type opener func(name string) (io.ReadCloser, error)

func openFeed(src string) (opener, func() error, error) {
	info, err := os.Stat(src)
	if err != nil {
		return nil, nil, err
	}
	if info.IsDir() {
		open := func(name string) (io.ReadCloser, error) {
			f, err := os.Open(filepath.Join(src, name))
			if errors.Is(err, fs.ErrNotExist) {
				return nil, errMissingFile
			}
			return f, err
		}
		return open, func() error { return nil }, nil
	}
	zr, err := zip.OpenReader(src)
	if err != nil {
		return nil, nil, fmt.Errorf("%s is neither a directory nor a zip file: %w", src, err)
	}
	files := make(map[string]*zip.File, len(zr.File))
	for _, f := range zr.File {
		base := path.Base(f.Name) // GTFS zips sometimes nest the files in a folder
		if _, dup := files[base]; !dup {
			files[base] = f
		}
	}
	open := func(name string) (io.ReadCloser, error) {
		f, ok := files[name]
		if !ok {
			return nil, errMissingFile
		}
		return f.Open()
	}
	return open, zr.Close, nil
}

// record is one CSV row, accessed by column name.
type record struct {
	fields []string
	idx    map[string]int
}

func (r *record) get(col string) string {
	i, ok := r.idx[col]
	if !ok || i >= len(r.fields) {
		return ""
	}
	return strings.TrimSpace(r.fields[i])
}

// readTable calls fn for every row of a GTFS table. Optional tables that are
// absent are skipped; required columns must be present in the header.
func readTable(open opener, name string, optional bool, required []string, fn func(*record) error) error {
	rc, err := open(name)
	if errors.Is(err, errMissingFile) {
		if optional {
			return nil
		}
		return fmt.Errorf("%s: required file is missing", name)
	}
	if err != nil {
		return err
	}
	defer rc.Close()

	r := csv.NewReader(bufio.NewReaderSize(rc, 1<<20))
	r.ReuseRecord = true
	r.FieldsPerRecord = -1
	r.LazyQuotes = true

	header, err := r.Read()
	if err != nil {
		return fmt.Errorf("%s: reading header: %w", name, err)
	}
	idx := make(map[string]int, len(header))
	for i, h := range header {
		idx[strings.TrimPrefix(strings.TrimSpace(h), "\ufeff")] = i
	}
	for _, col := range required {
		if _, ok := idx[col]; !ok {
			return fmt.Errorf("%s: missing column %q", name, col)
		}
	}
	rec := &record{idx: idx}
	for line := 2; ; line++ {
		fields, err := r.Read()
		if err == io.EOF {
			return nil
		}
		if err != nil {
			return fmt.Errorf("%s line %d: %w", name, line, err)
		}
		rec.fields = fields
		if err := fn(rec); err != nil {
			return fmt.Errorf("%s line %d: %w", name, line, err)
		}
	}
}

// serviceDef is a service pattern: a weekly calendar plus date exceptions.
type serviceDef struct {
	id         string
	days       [7]bool      // indexed by time.Weekday, Sunday = 0
	start, end int          // YYYYMMDD range from calendar.txt
	exceptions map[int]bool // YYYYMMDD -> true (added) or false (removed)
}

type tripDef struct {
	id, routeID, headsign string
	svc                   int32 // index into feed.services
}

// stopTime is one visit of a trip at a stop. Times are seconds after midnight
// of the trip's first service day; -1 means unknown until filled in.
type stopTime struct {
	trip, seq, stop int32
	arr, dep        int32
}

type transferDef struct {
	from, to int32
	kind     int   // transfer_type: 0 recommended, 1 timed, 2 min time, 3 not possible
	minTime  int32 // seconds, 0 if unspecified
}

// feed is the parsed GTFS data, with names resolved to dense indexes.
type feed struct {
	stopIDs      []string
	stopNames    []string
	stopIndex    map[string]int32
	routeNames   map[string]string
	trips        []tripDef
	tripIndex    map[string]int32
	services     []*serviceDef
	serviceIndex map[string]int32
	stopTimes    []stopTime // grouped by trip, ordered by stop_sequence
	tripStart    []int32    // stopTimes[tripStart[t]:tripStart[t+1]] belong to trip t
	transfers    []transferDef
}

func (f *feed) service(id string) int32 {
	if i, ok := f.serviceIndex[id]; ok {
		return i
	}
	f.services = append(f.services, &serviceDef{id: id, exceptions: map[int]bool{}})
	i := int32(len(f.services) - 1)
	f.serviceIndex[id] = i
	return i
}

// activeOn reports, for every service, whether it runs on the given date.
func (f *feed) activeOn(date int) []bool {
	wd := dateOf(date).Weekday()
	out := make([]bool, len(f.services))
	for i, s := range f.services {
		on := s.start <= date && date <= s.end && s.days[wd]
		if v, ok := s.exceptions[date]; ok {
			on = v
		}
		out[i] = on
	}
	return out
}

func (f *feed) routeName(routeID string) string {
	if n := f.routeNames[routeID]; n != "" {
		return n
	}
	return routeID
}

// parseFeed reads all tables. It fails on malformed rows and on references to
// unknown stops or trips, so that a bad feed is reported rather than planned on.
func parseFeed(open opener) (*feed, error) {
	f := &feed{
		stopIndex:    map[string]int32{},
		routeNames:   map[string]string{},
		tripIndex:    map[string]int32{},
		serviceIndex: map[string]int32{},
	}

	if err := readTable(open, "stops.txt", false, []string{"stop_id"}, func(r *record) error {
		id := r.get("stop_id")
		if id == "" {
			return errors.New("empty stop_id")
		}
		if _, dup := f.stopIndex[id]; dup {
			return fmt.Errorf("duplicate stop_id %q", id)
		}
		name := r.get("stop_name")
		if name == "" {
			name = id
		}
		f.stopIndex[id] = int32(len(f.stopIDs))
		f.stopIDs = append(f.stopIDs, id)
		f.stopNames = append(f.stopNames, name)
		return nil
	}); err != nil {
		return nil, err
	}

	if err := readTable(open, "routes.txt", true, []string{"route_id"}, func(r *record) error {
		name := r.get("route_short_name")
		if name == "" {
			name = r.get("route_long_name")
		}
		f.routeNames[r.get("route_id")] = name
		return nil
	}); err != nil {
		return nil, err
	}

	dayCols := map[string]time.Weekday{
		"sunday": 0, "monday": 1, "tuesday": 2, "wednesday": 3,
		"thursday": 4, "friday": 5, "saturday": 6,
	}
	if err := readTable(open, "calendar.txt", true, []string{"service_id", "start_date", "end_date"}, func(r *record) error {
		s := f.services[f.service(r.get("service_id"))]
		for col, wd := range dayCols {
			s.days[wd] = r.get(col) == "1"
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

	if err := readTable(open, "calendar_dates.txt", true, []string{"service_id", "date", "exception_type"}, func(r *record) error {
		s := f.services[f.service(r.get("service_id"))]
		d, err := parseDate(r.get("date"))
		if err != nil {
			return err
		}
		switch r.get("exception_type") {
		case "1":
			s.exceptions[d] = true
		case "2":
			s.exceptions[d] = false
		default:
			return fmt.Errorf("bad exception_type %q", r.get("exception_type"))
		}
		return nil
	}); err != nil {
		return nil, err
	}

	if err := readTable(open, "trips.txt", false, []string{"trip_id", "route_id", "service_id"}, func(r *record) error {
		id := r.get("trip_id")
		if _, dup := f.tripIndex[id]; dup {
			return fmt.Errorf("duplicate trip_id %q", id)
		}
		f.tripIndex[id] = int32(len(f.trips))
		f.trips = append(f.trips, tripDef{
			id:       id,
			routeID:  r.get("route_id"),
			headsign: r.get("trip_headsign"),
			svc:      f.service(r.get("service_id")),
		})
		return nil
	}); err != nil {
		return nil, err
	}

	if err := readTable(open, "stop_times.txt", false, []string{"trip_id", "stop_id", "stop_sequence"}, func(r *record) error {
		t, ok := f.tripIndex[r.get("trip_id")]
		if !ok {
			return fmt.Errorf("unknown trip_id %q", r.get("trip_id"))
		}
		s, ok := f.stopIndex[r.get("stop_id")]
		if !ok {
			return fmt.Errorf("unknown stop_id %q", r.get("stop_id"))
		}
		seq, err := strconv.Atoi(r.get("stop_sequence"))
		if err != nil {
			return fmt.Errorf("bad stop_sequence %q", r.get("stop_sequence"))
		}
		arr, err := parseOptionalClock(r.get("arrival_time"))
		if err != nil {
			return err
		}
		dep, err := parseOptionalClock(r.get("departure_time"))
		if err != nil {
			return err
		}
		f.stopTimes = append(f.stopTimes, stopTime{trip: t, seq: int32(seq), stop: s, arr: arr, dep: dep})
		return nil
	}); err != nil {
		return nil, err
	}

	slices.SortFunc(f.stopTimes, func(a, b stopTime) int {
		if a.trip != b.trip {
			return cmp.Compare(a.trip, b.trip)
		}
		return cmp.Compare(a.seq, b.seq)
	})
	f.tripStart = make([]int32, len(f.trips)+1)
	for _, st := range f.stopTimes {
		f.tripStart[st.trip+1]++
	}
	for t := 1; t <= len(f.trips); t++ {
		f.tripStart[t] += f.tripStart[t-1]
	}
	for t := range f.trips {
		seg := f.stopTimes[f.tripStart[t]:f.tripStart[t+1]]
		if err := fillTimes(seg); err != nil {
			return nil, fmt.Errorf("trip %q: %w", f.trips[t].id, err)
		}
	}

	if err := readTable(open, "transfers.txt", true, []string{"from_stop_id", "to_stop_id"}, func(r *record) error {
		from, ok := f.stopIndex[r.get("from_stop_id")]
		if !ok {
			return fmt.Errorf("unknown from_stop_id %q", r.get("from_stop_id"))
		}
		to, ok := f.stopIndex[r.get("to_stop_id")]
		if !ok {
			return fmt.Errorf("unknown to_stop_id %q", r.get("to_stop_id"))
		}
		kind := 0
		if v := r.get("transfer_type"); v != "" {
			k, err := strconv.Atoi(v)
			if err != nil {
				return fmt.Errorf("bad transfer_type %q", v)
			}
			kind = k
		}
		minTime := int32(0)
		if v := r.get("min_transfer_time"); v != "" {
			m, err := strconv.Atoi(v)
			if err != nil || m < 0 {
				return fmt.Errorf("bad min_transfer_time %q", v)
			}
			minTime = int32(m)
		}
		f.transfers = append(f.transfers, transferDef{from: from, to: to, kind: kind, minTime: minTime})
		return nil
	}); err != nil {
		return nil, err
	}
	return f, nil
}

func parseOptionalClock(s string) (int32, error) {
	if s == "" {
		return -1, nil
	}
	return parseClock(s)
}

// fillTimes completes the times of one trip. GTFS allows a missing arrival or
// departure at intermediate stops (interpolated stops); those are estimated
// from the neighbouring known times, spread evenly across the stops.
func fillTimes(seg []stopTime) error {
	for i := range seg {
		if seg[i].arr < 0 && seg[i].dep >= 0 {
			seg[i].arr = seg[i].dep
		}
		if seg[i].dep < 0 && seg[i].arr >= 0 {
			seg[i].dep = seg[i].arr
		}
	}
	n := len(seg)
	prev := -1
	for i := 0; i < n; {
		if seg[i].arr >= 0 {
			prev = i
			i++
			continue
		}
		j := i
		for j < n && seg[j].arr < 0 {
			j++
		}
		switch {
		case prev < 0 && j == n:
			return errNoTimes
		case prev < 0:
			for k := i; k < j; k++ {
				seg[k].arr = seg[j].arr
			}
		case j == n:
			for k := i; k < j; k++ {
				seg[k].arr = seg[prev].arr
			}
		default:
			a, b := int64(seg[prev].arr), int64(seg[j].arr)
			span := int64(j - prev)
			for k := i; k < j; k++ {
				seg[k].arr = int32(a + (b-a)*int64(k-prev)/span)
			}
		}
		i = j
	}
	for i := range seg {
		if seg[i].dep < 0 {
			seg[i].dep = seg[i].arr
		}
	}
	return nil
}
