package main

// Loading of a GTFS feed (directory or .zip) into a Network.

import (
	"archive/zip"
	"encoding/csv"
	"errors"
	"fmt"
	"io"
	"io/fs"
	"os"
	"sort"
	"strconv"
	"strings"
	"time"
)

const (
	daySec = 86400
	// Largest accepted timetable time; guards against corrupt data and overflow.
	maxClock = 7 * daySec
)

type Stop struct {
	ID, Name, Parent string
	Lat, Lon         float64
	HasPos           bool
}

type Service struct {
	Weekdays   [7]bool // indexed by time.Weekday
	Start, End int     // YYYYMMDD, inclusive; 0 if only exceptions are given
	Exceptions map[int]bool
}

func (s *Service) ActiveOn(d time.Time) bool {
	k := dateKey(d)
	if v, ok := s.Exceptions[k]; ok {
		return v
	}
	return k >= s.Start && k <= s.End && s.Weekdays[d.Weekday()]
}

func dateKey(d time.Time) int { return d.Year()*10000 + int(d.Month())*100 + d.Day() }

type StopTime struct {
	Stop      int32
	Arr, Dep  int32 // seconds after the start of the service day
	NoPickup  bool
	NoDropoff bool
}

type Trip struct {
	ID, Line, Headsign string
	Service            int32
	Times              []StopTime
}

type Footpath struct {
	To   int32
	Walk int32 // seconds
}

// Input is the parsed timetable, before indexing.
type Input struct {
	Stops    []Stop
	Services []Service
	Trips    []Trip
	// Transfers as listed in transfers.txt (stop level rows only).
	Transfers []Transfer
	Warnings  []string
}

type Transfer struct {
	From, To  int32
	Type, Min int
}

type table struct {
	r    *csv.Reader
	cols map[string]int
	rec  []string
	name string
	err  error
}

// openTable returns (nil, nil) when an optional file is absent.
func openTable(fsys fs.FS, name string, optional bool, required ...string) (*table, func(), error) {
	f, err := fsys.Open(name)
	if err != nil {
		if optional && errors.Is(err, fs.ErrNotExist) {
			return nil, func() {}, nil
		}
		return nil, nil, fmt.Errorf("cannot open %s: %w", name, err)
	}
	r := csv.NewReader(f)
	r.FieldsPerRecord = -1
	r.ReuseRecord = true
	r.LazyQuotes = true
	head, err := r.Read()
	if err != nil {
		f.Close()
		return nil, nil, fmt.Errorf("%s: cannot read header: %w", name, err)
	}
	t := &table{r: r, cols: map[string]int{}, name: name}
	for i, h := range head {
		t.cols[strings.TrimSpace(strings.TrimPrefix(h, "\ufeff"))] = i
	}
	for _, c := range required {
		if _, ok := t.cols[c]; !ok {
			f.Close()
			return nil, nil, fmt.Errorf("%s: missing column %q", name, c)
		}
	}
	return t, func() { f.Close() }, nil
}

func (t *table) next() bool {
	rec, err := t.r.Read()
	if err != nil {
		if err != io.EOF {
			t.err = fmt.Errorf("%s: %w", t.name, err)
		}
		return false
	}
	t.rec = rec
	return true
}

func (t *table) get(col string) string {
	i, ok := t.cols[col]
	if !ok || i >= len(t.rec) {
		return ""
	}
	return strings.TrimSpace(t.rec[i])
}

// parseClock parses H:MM or H:MM:SS; hours may exceed 23.
func parseClock(s string) (int32, error) {
	p := strings.Split(s, ":")
	if len(p) != 2 && len(p) != 3 {
		return 0, fmt.Errorf("bad time %q", s)
	}
	total := 0
	for i := 0; i < 3; i++ {
		v := 0
		if i < len(p) {
			n, err := strconv.Atoi(p[i])
			if err != nil || n < 0 || (i > 0 && n > 59) || n > maxClock/3600 {
				return 0, fmt.Errorf("bad time %q", s)
			}
			v = n
		}
		total = total*60 + v
	}
	if total > maxClock {
		return 0, fmt.Errorf("time %q too large", s)
	}
	return int32(total), nil
}

// LoadFeed reads a GTFS feed from a directory or a zip file.
func LoadFeed(path string) (*Input, error) {
	st, err := os.Stat(path)
	if err != nil {
		return nil, err
	}
	if st.IsDir() {
		return loadFS(os.DirFS(path))
	}
	z, err := zip.OpenReader(path)
	if err != nil {
		return nil, fmt.Errorf("%s is neither a directory nor a zip file: %w", path, err)
	}
	defer z.Close()
	return loadFS(z)
}

func loadFS(fsys fs.FS) (*Input, error) {
	in := &Input{}
	stopIdx, err := loadStops(fsys, in)
	if err != nil {
		return nil, err
	}
	svcIdx, err := loadServices(fsys, in)
	if err != nil {
		return nil, err
	}
	if err := loadTrips(fsys, in, stopIdx, svcIdx); err != nil {
		return nil, err
	}
	if err := loadTransfers(fsys, in, stopIdx); err != nil {
		return nil, err
	}
	return in, nil
}

func loadStops(fsys fs.FS, in *Input) (map[string]int32, error) {
	t, done, err := openTable(fsys, "stops.txt", false, "stop_id")
	if err != nil {
		return nil, err
	}
	defer done()
	idx := map[string]int32{}
	for t.next() {
		id := strings.Clone(t.get("stop_id"))
		if _, dup := idx[id]; dup || id == "" {
			return nil, fmt.Errorf("stops.txt: empty or duplicate stop_id %q", id)
		}
		s := Stop{ID: id, Name: strings.Clone(t.get("stop_name")), Parent: strings.Clone(t.get("parent_station"))}
		lat, e1 := strconv.ParseFloat(t.get("stop_lat"), 64)
		lon, e2 := strconv.ParseFloat(t.get("stop_lon"), 64)
		if e1 == nil && e2 == nil {
			s.Lat, s.Lon, s.HasPos = lat, lon, true
		}
		idx[id] = int32(len(in.Stops))
		in.Stops = append(in.Stops, s)
	}
	return idx, t.err
}

func loadServices(fsys fs.FS, in *Input) (map[string]int32, error) {
	idx := map[string]int32{}
	get := func(id string) *Service {
		i, ok := idx[id]
		if !ok {
			i = int32(len(in.Services))
			idx[strings.Clone(id)] = i
			in.Services = append(in.Services, Service{Exceptions: map[int]bool{}})
		}
		return &in.Services[i]
	}
	date := func(t *table, col string) (int, error) {
		d, err := time.Parse("20060102", t.get(col))
		if err != nil {
			return 0, fmt.Errorf("%s: bad date %q", t.name, t.get(col))
		}
		return dateKey(d), nil
	}

	cal, done, err := openTable(fsys, "calendar.txt", true, "service_id", "start_date", "end_date")
	if err != nil {
		return nil, err
	}
	defer done()
	if cal != nil {
		days := [7]string{"sunday", "monday", "tuesday", "wednesday", "thursday", "friday", "saturday"}
		for cal.next() {
			s := get(cal.get("service_id"))
			for i, d := range days {
				s.Weekdays[i] = cal.get(d) == "1"
			}
			if s.Start, err = date(cal, "start_date"); err != nil {
				return nil, err
			}
			if s.End, err = date(cal, "end_date"); err != nil {
				return nil, err
			}
		}
		if cal.err != nil {
			return nil, cal.err
		}
	}

	ex, done2, err := openTable(fsys, "calendar_dates.txt", true, "service_id", "date", "exception_type")
	if err != nil {
		return nil, err
	}
	defer done2()
	if ex != nil {
		for ex.next() {
			d, err := date(ex, "date")
			if err != nil {
				return nil, err
			}
			get(ex.get("service_id")).Exceptions[d] = ex.get("exception_type") == "1"
		}
		if ex.err != nil {
			return nil, ex.err
		}
	}
	if cal == nil && ex == nil {
		in.Warnings = append(in.Warnings, "no calendar.txt or calendar_dates.txt: every trip is assumed to run every day")
	}
	return idx, nil
}

type rawTime struct {
	seq      int
	st       StopTime
	hasTimes bool
}

func loadTrips(fsys fs.FS, in *Input, stopIdx, svcIdx map[string]int32) error {
	lines := map[string]string{}
	rt, done, err := openTable(fsys, "routes.txt", false, "route_id")
	if err != nil {
		return err
	}
	defer done()
	for rt.next() {
		name := rt.get("route_short_name")
		if name == "" {
			name = rt.get("route_long_name")
		}
		if name == "" {
			name = rt.get("route_id")
		}
		lines[strings.Clone(rt.get("route_id"))] = strings.Clone(name)
	}
	if rt.err != nil {
		return rt.err
	}

	hasCalendar := len(svcIdx) > 0
	for _, f := range []string{"calendar.txt", "calendar_dates.txt"} {
		if _, err := fs.Stat(fsys, f); err == nil {
			hasCalendar = true
		}
	}

	tt, done2, err := openTable(fsys, "trips.txt", false, "trip_id", "route_id", "service_id")
	if err != nil {
		return err
	}
	defer done2()
	var trips []Trip
	tripIdx := map[string]int{}
	headsigns := map[string]string{}
	noService := 0
	for tt.next() {
		id := strings.Clone(tt.get("trip_id"))
		if _, dup := tripIdx[id]; dup || id == "" {
			return fmt.Errorf("trips.txt: empty or duplicate trip_id %q", id)
		}
		line, ok := lines[tt.get("route_id")]
		if !ok {
			return fmt.Errorf("trips.txt: trip %q uses unknown route_id %q", id, tt.get("route_id"))
		}
		sid := tt.get("service_id")
		svc, ok := svcIdx[sid]
		if !ok {
			svc = int32(len(in.Services))
			svcIdx[strings.Clone(sid)] = svc
			s := Service{Exceptions: map[int]bool{}}
			if hasCalendar {
				noService++ // never active
			} else {
				s.Weekdays = [7]bool{true, true, true, true, true, true, true}
				s.End = 99991231
			}
			in.Services = append(in.Services, s)
		}
		h := tt.get("trip_headsign")
		if v, ok := headsigns[h]; ok {
			h = v
		} else {
			h = strings.Clone(h)
			headsigns[h] = h
		}
		tripIdx[id] = len(trips)
		trips = append(trips, Trip{ID: id, Line: line, Headsign: h, Service: svc})
	}
	if tt.err != nil {
		return tt.err
	}
	if noService > 0 {
		in.Warnings = append(in.Warnings, fmt.Sprintf("%d service_id(s) are missing from the calendar; their trips never run", noService))
	}

	st, done3, err := openTable(fsys, "stop_times.txt", false, "trip_id", "stop_id", "stop_sequence", "arrival_time", "departure_time")
	if err != nil {
		return err
	}
	defer done3()
	raw := make([][]rawTime, len(trips))
	bad := make([]string, len(trips))
	for st.next() {
		ti, ok := tripIdx[st.get("trip_id")]
		if !ok {
			return fmt.Errorf("stop_times.txt: unknown trip_id %q", st.get("trip_id"))
		}
		var r rawTime
		stop, ok := stopIdx[st.get("stop_id")]
		if !ok {
			bad[ti] = "unknown stop " + strconv.Quote(st.get("stop_id"))
			continue
		}
		r.st.Stop = stop
		if r.seq, err = strconv.Atoi(st.get("stop_sequence")); err != nil {
			bad[ti] = "bad stop_sequence"
			continue
		}
		a, d := st.get("arrival_time"), st.get("departure_time")
		if a == "" {
			a = d
		}
		if d == "" {
			d = a
		}
		if a != "" {
			var e1, e2 error
			r.st.Arr, e1 = parseClock(a)
			r.st.Dep, e2 = parseClock(d)
			if e1 != nil || e2 != nil {
				bad[ti] = "unreadable time"
				continue
			}
			r.hasTimes = true
		}
		r.st.NoPickup = st.get("pickup_type") == "1"
		r.st.NoDropoff = st.get("drop_off_type") == "1"
		raw[ti] = append(raw[ti], r)
	}
	if st.err != nil {
		return st.err
	}

	skipped, example := 0, ""
	for i := range trips {
		var times []StopTime
		if bad[i] == "" {
			times, bad[i] = cleanTimes(raw[i])
		}
		raw[i] = nil
		if bad[i] != "" {
			if skipped == 0 {
				example = fmt.Sprintf("trip %q: %s", trips[i].ID, bad[i])
			}
			skipped++
			continue
		}
		trips[i].Times = times
	}
	if skipped > 0 {
		in.Warnings = append(in.Warnings, fmt.Sprintf("ignored %d invalid trip(s), e.g. %s", skipped, example))
	}
	return expandFrequencies(fsys, in, trips, tripIdx)
}

// cleanTimes orders a trip's calls, fills in untimed stops by linear
// interpolation and rejects trips that go back in time.
func cleanTimes(r []rawTime) ([]StopTime, string) {
	if len(r) < 2 {
		return nil, "fewer than two stops"
	}
	less := func(i, j int) bool { return r[i].seq < r[j].seq }
	if !sort.SliceIsSorted(r, less) {
		sort.Slice(r, less)
	}
	if !r[0].hasTimes || !r[len(r)-1].hasTimes {
		return nil, "first or last stop has no time"
	}
	out := make([]StopTime, len(r))
	prev := 0
	for i := range r {
		if i > 0 && r[i].seq == r[i-1].seq {
			return nil, "duplicate stop_sequence"
		}
		out[i] = r[i].st
		if !r[i].hasTimes {
			continue
		}
		if r[i].st.Dep < r[i].st.Arr || (i > 0 && r[i].st.Arr < out[prev].Dep) {
			return nil, "times go backwards"
		}
		from, span := out[prev].Dep, r[i].st.Arr-out[prev].Dep
		for j := prev + 1; j < i; j++ {
			v := from + int32(int64(span)*int64(j-prev)/int64(i-prev))
			out[j].Arr, out[j].Dep = v, v
		}
		prev = i
	}
	return out, ""
}

// expandFrequencies turns headway based trips into individual departures.
func expandFrequencies(fsys fs.FS, in *Input, trips []Trip, tripIdx map[string]int) error {
	f, done, err := openTable(fsys, "frequencies.txt", true, "trip_id", "start_time", "end_time", "headway_secs")
	if err != nil {
		return err
	}
	defer done()
	templated := map[int]bool{}
	approx := false
	if f != nil {
		for f.next() {
			i, ok := tripIdx[f.get("trip_id")]
			if !ok {
				return fmt.Errorf("frequencies.txt: unknown trip_id %q", f.get("trip_id"))
			}
			start, e1 := parseClock(f.get("start_time"))
			end, e2 := parseClock(f.get("end_time"))
			head, e3 := strconv.Atoi(f.get("headway_secs"))
			if e1 != nil || e2 != nil || e3 != nil || head <= 0 {
				return fmt.Errorf("frequencies.txt: bad row for trip %q", trips[i].ID)
			}
			templated[i] = true
			base := trips[i]
			if base.Times == nil {
				continue
			}
			approx = approx || f.get("exact_times") != "1"
			for s := int(start); s < int(end); s += head {
				shift := int32(s) - base.Times[0].Dep
				c := base
				c.Times = make([]StopTime, len(base.Times))
				for k, x := range base.Times {
					x.Arr += shift
					x.Dep += shift
					c.Times[k] = x
				}
				// The template's first arrival may precede its departure.
				c.Times[0].Arr = max(c.Times[0].Arr, 0)
				in.Trips = append(in.Trips, c)
			}
		}
		if f.err != nil {
			return f.err
		}
	}
	for i, t := range trips {
		if t.Times != nil && !templated[i] {
			in.Trips = append(in.Trips, t)
		}
	}
	if approx {
		in.Warnings = append(in.Warnings, "some lines are frequency based (exact_times=0): their departure times are approximate")
	}
	return nil
}

func loadTransfers(fsys fs.FS, in *Input, stopIdx map[string]int32) error {
	t, done, err := openTable(fsys, "transfers.txt", true, "from_stop_id", "to_stop_id")
	if err != nil || t == nil {
		return err
	}
	defer done()
	ignored := 0
	for t.next() {
		typ, _ := strconv.Atoi(t.get("transfer_type"))
		if t.get("from_route_id")+t.get("to_route_id")+t.get("from_trip_id")+t.get("to_trip_id") != "" || typ > 3 {
			ignored++
			continue
		}
		a, ok1 := stopIdx[t.get("from_stop_id")]
		b, ok2 := stopIdx[t.get("to_stop_id")]
		if !ok1 || !ok2 {
			ignored++
			continue
		}
		m, _ := strconv.Atoi(t.get("min_transfer_time"))
		in.Transfers = append(in.Transfers, Transfer{From: a, To: b, Type: typ, Min: min(max(m, 0), daySec)})
	}
	if ignored > 0 {
		in.Warnings = append(in.Warnings, fmt.Sprintf("ignored %d transfers.txt row(s) (route/trip specific, in-seat, or unknown stop)", ignored))
	}
	return t.err
}
