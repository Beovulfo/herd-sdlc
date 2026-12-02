package busplanner

import (
	"cmp"
	"encoding/csv"
	"errors"
	"fmt"
	"io"
	"os"
	"path/filepath"
	"slices"
	"strconv"
	"strings"
	"time"
)

// weekdayColumns maps day numbers (0 = Sunday) to calendar.txt column names.
var weekdayColumns = [7]string{"sunday", "monday", "tuesday", "wednesday", "thursday", "friday", "saturday"}

// Load reads a GTFS feed directory and builds the indexes used by the planner.
//
// Required: stops.txt, trips.txt, stop_times.txt, and calendar.txt and/or
// calendar_dates.txt. Optional: routes.txt (for route names) and
// frequencies.txt (headway-based services are expanded into concrete trips).
//
// Row-level problems (unknown ids, bad times, out-of-order times) do not stop
// the load; they are counted and reported in Timetable.Warnings.
func Load(dir string) (*Timetable, error) {
	b := &builder{
		tt:      &Timetable{stopIdx: map[string]int32{}},
		svcIdx:  map[string]int32{},
		routeIx: map[string]int32{},
		tripIdx: map[string]int32{},
		counts:  map[string]int{},
	}
	if err := b.loadStops(filepath.Join(dir, "stops.txt")); err != nil {
		return nil, err
	}
	if err := b.loadRoutes(filepath.Join(dir, "routes.txt")); err != nil {
		return nil, err
	}
	if err := b.loadCalendar(dir); err != nil {
		return nil, err
	}
	if err := b.loadTrips(filepath.Join(dir, "trips.txt")); err != nil {
		return nil, err
	}
	if err := b.loadFrequencies(filepath.Join(dir, "frequencies.txt")); err != nil {
		return nil, err
	}
	if err := b.loadStopTimes(filepath.Join(dir, "stop_times.txt")); err != nil {
		return nil, err
	}
	b.finish()
	return b.tt, nil
}

type tripMeta struct {
	id      string
	route   int32
	service int32
	freqs   []frequency
}

type frequency struct {
	start, end, headway int32
}

// stopRow is one stop_times.txt row. arr or dep is -1 when the feed leaves it empty.
type stopRow struct {
	trip, seq, stop, arr, dep int32
}

type builder struct {
	tt      *Timetable
	svcIdx  map[string]int32
	svcSets []map[int32]bool // service -> set of day numbers it runs on
	routeIx map[string]int32
	tripIdx map[string]int32
	metas   []tripMeta
	rows    []stopRow
	counts  map[string]int
}

func (b *builder) count(msg string) { b.counts[msg]++ }

func (b *builder) loadStops(path string) error {
	return eachRow(path, func(c *csvFile) error {
		id := c.get("stop_id")
		if id == "" {
			return errors.New("row with empty stop_id")
		}
		if _, dup := b.tt.stopIdx[id]; dup {
			return fmt.Errorf("duplicate stop_id %q", id)
		}
		lat, _ := strconv.ParseFloat(c.get("stop_lat"), 64)
		lon, _ := strconv.ParseFloat(c.get("stop_lon"), 64)
		b.tt.stopIdx[id] = int32(len(b.tt.Stops))
		b.tt.Stops = append(b.tt.Stops, Stop{ID: id, Name: c.get("stop_name"), Lat: lat, Lon: lon})
		return nil
	})
}

func (b *builder) route(id string) int32 {
	if i, ok := b.routeIx[id]; ok {
		return i
	}
	i := int32(len(b.tt.Routes))
	b.routeIx[id] = i
	b.tt.Routes = append(b.tt.Routes, id)
	return i
}

func (b *builder) loadRoutes(path string) error {
	if !exists(path) {
		return nil
	}
	return eachRow(path, func(c *csvFile) error {
		id := c.get("route_id")
		name := c.get("route_short_name")
		if name == "" {
			name = c.get("route_long_name")
		}
		if name == "" {
			name = id
		}
		b.tt.Routes[b.route(id)] = name
		return nil
	})
}

func (b *builder) service(id string) int32 {
	if i, ok := b.svcIdx[id]; ok {
		return i
	}
	i := int32(len(b.svcSets))
	b.svcIdx[id] = i
	b.svcSets = append(b.svcSets, map[int32]bool{})
	return i
}

func (b *builder) loadCalendar(dir string) error {
	cal := filepath.Join(dir, "calendar.txt")
	exc := filepath.Join(dir, "calendar_dates.txt")
	if !exists(cal) && !exists(exc) {
		return errors.New("feed has neither calendar.txt nor calendar_dates.txt")
	}
	if exists(cal) {
		err := eachRow(cal, func(c *csvFile) error {
			set := b.svcSets[b.service(c.get("service_id"))]
			start, err1 := parseGTFSDate(c.get("start_date"))
			end, err2 := parseGTFSDate(c.get("end_date"))
			if err1 != nil || err2 != nil {
				b.count("calendar row with bad start_date or end_date")
				return nil
			}
			var runs [7]bool
			for wd, col := range weekdayColumns {
				runs[wd] = c.get(col) == "1"
			}
			for d := start; d <= end; d++ {
				if runs[weekdayOf(d)] {
					set[d] = true
				}
			}
			return nil
		})
		if err != nil {
			return err
		}
	}
	if exists(exc) {
		return eachRow(exc, func(c *csvFile) error {
			set := b.svcSets[b.service(c.get("service_id"))]
			d, err := parseGTFSDate(c.get("date"))
			if err != nil {
				b.count("calendar_dates row with bad date")
				return nil
			}
			switch c.get("exception_type") {
			case "1":
				set[d] = true
			case "2":
				delete(set, d)
			default:
				b.count("calendar_dates row with bad exception_type")
			}
			return nil
		})
	}
	return nil
}

func (b *builder) loadTrips(path string) error {
	return eachRow(path, func(c *csvFile) error {
		id := c.get("trip_id")
		if id == "" {
			return errors.New("row with empty trip_id")
		}
		if _, dup := b.tripIdx[id]; dup {
			return fmt.Errorf("duplicate trip_id %q", id)
		}
		b.tripIdx[id] = int32(len(b.metas))
		b.metas = append(b.metas, tripMeta{
			id:      id,
			route:   b.route(c.get("route_id")),
			service: b.service(c.get("service_id")),
		})
		return nil
	})
}

func (b *builder) loadFrequencies(path string) error {
	if !exists(path) {
		return nil
	}
	return eachRow(path, func(c *csvFile) error {
		ti, ok := b.tripIdx[c.get("trip_id")]
		if !ok {
			b.count("frequencies row for unknown trip_id")
			return nil
		}
		start, ok1 := parseGTFSTime(c.get("start_time"))
		end, ok2 := parseGTFSTime(c.get("end_time"))
		headway, err := strconv.Atoi(c.get("headway_secs"))
		if !ok1 || !ok2 || err != nil || headway <= 0 || end <= start {
			b.count("frequencies row with invalid times or headway")
			return nil
		}
		b.metas[ti].freqs = append(b.metas[ti].freqs, frequency{start, end, int32(headway)})
		return nil
	})
}

func (b *builder) loadStopTimes(path string) error {
	return eachRow(path, func(c *csvFile) error {
		ti, ok := b.tripIdx[c.get("trip_id")]
		if !ok {
			b.count("stop_times row for unknown trip_id")
			return nil
		}
		si, ok := b.tt.stopIdx[c.get("stop_id")]
		if !ok {
			b.count("stop_times row for unknown stop_id")
			return nil
		}
		seq, err := strconv.Atoi(c.get("stop_sequence"))
		if err != nil {
			b.count("stop_times row with bad stop_sequence")
			return nil
		}
		arr, okA := parseGTFSTime(c.get("arrival_time"))
		dep, okD := parseGTFSTime(c.get("departure_time"))
		r := stopRow{trip: ti, seq: int32(seq), stop: si, arr: arr, dep: dep}
		if !okA {
			r.arr = -1
		}
		if !okD {
			r.dep = -1
		}
		b.rows = append(b.rows, r)
		return nil
	})
}

// finish groups stop times per trip, expands frequencies, builds the
// connection list and the per-stop and connectivity indexes.
func (b *builder) finish() {
	tt := b.tt
	tt.services = make([][]int32, len(b.svcSets))
	for i, set := range b.svcSets {
		days := make([]int32, 0, len(set))
		for d := range set {
			days = append(days, d)
		}
		slices.Sort(days)
		tt.services[i] = days
	}

	// Counting sort of the rows by trip, then by stop_sequence within a trip.
	n := len(b.metas)
	start := make([]int32, n+1)
	for _, r := range b.rows {
		start[r.trip+1]++
	}
	for i := 1; i <= n; i++ {
		start[i] += start[i-1]
	}
	ordered := make([]stopRow, len(b.rows))
	next := slices.Clone(start[:n])
	for _, r := range b.rows {
		ordered[next[r.trip]] = r
		next[r.trip]++
	}
	b.rows = nil

	for ti := range b.metas {
		group := ordered[start[ti]:start[ti+1]]
		slices.SortFunc(group, func(a, c stopRow) int { return cmp.Compare(a.seq, c.seq) })
		m := &b.metas[ti]
		stops, arr, dep, ok := b.resolveTimes(group)
		if !ok {
			b.count("trip skipped: fewer than 2 stops or times that cannot be resolved")
			continue
		}
		if len(m.freqs) == 0 {
			b.addTrip(m, m.id, stops, arr, dep)
			continue
		}
		// Frequency-based trip: the stop_times are a template whose first
		// departure is shifted to each headway slot.
		base := dep[0]
		for _, f := range m.freqs {
			for t := f.start; t < f.end; t += f.headway {
				shift := t - base
				a2 := make([]int32, len(arr))
				d2 := make([]int32, len(dep))
				for i := range arr {
					a2[i] = arr[i] + shift
					d2[i] = dep[i] + shift
				}
				b.addTrip(m, fmt.Sprintf("%s@%02d:%02d:%02d", m.id, t/3600, t/60%60, t%60), stops, a2, d2)
			}
		}
	}

	// Connections: one per consecutive pair of stops of a trip.
	total := 0
	for _, t := range tt.Trips {
		if len(t.Stops) > 1 {
			total += len(t.Stops) - 1
		}
	}
	conns := make([]connection, 0, total)
	for ti, t := range tt.Trips {
		for i := 0; i+1 < len(t.Stops); i++ {
			conns = append(conns, connection{
				Dep:  t.Dep[i],
				Arr:  t.Arr[i+1],
				From: t.Stops[i],
				To:   t.Stops[i+1],
				Trip: int32(ti),
				Seq:  int32(i),
			})
		}
	}
	slices.SortFunc(conns, func(a, c connection) int {
		if d := cmp.Compare(a.Dep, c.Dep); d != 0 {
			return d
		}
		if d := cmp.Compare(a.Trip, c.Trip); d != 0 {
			return d
		}
		return cmp.Compare(a.Seq, c.Seq)
	})
	tt.conns = conns

	// Per-stop departure lists (CSR), each already sorted by departure time.
	ns := len(tt.Stops)
	tt.depStart = make([]int32, ns+1)
	for _, c := range conns {
		tt.depStart[c.From+1]++
	}
	for i := 1; i <= ns; i++ {
		tt.depStart[i] += tt.depStart[i-1]
	}
	tt.depConn = make([]int32, len(conns))
	nextDep := slices.Clone(tt.depStart[:ns])
	for ci, c := range conns {
		tt.depConn[nextDep[c.From]] = int32(ci)
		nextDep[c.From]++
	}

	// Connected components of the stop graph (ignoring time).
	parent := make([]int32, ns)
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
	for _, c := range conns {
		a, z := find(c.From), find(c.To)
		if a != z {
			parent[a] = z
		}
	}
	tt.comp = make([]int32, ns)
	for i := range tt.comp {
		tt.comp[i] = find(int32(i))
	}

	msgs := make([]string, 0, len(b.counts))
	for msg := range b.counts {
		msgs = append(msgs, msg)
	}
	slices.Sort(msgs)
	for _, msg := range msgs {
		tt.Warnings = append(tt.Warnings, fmt.Sprintf("%s: %d", msg, b.counts[msg]))
	}
}

func (b *builder) addTrip(m *tripMeta, id string, stops, arr, dep []int32) {
	b.tt.Trips = append(b.tt.Trips, Trip{
		ID:      id,
		Route:   m.route,
		Service: m.service,
		Stops:   stops,
		Arr:     arr,
		Dep:     dep,
	})
}

// resolveTimes returns the stop sequence and complete arrival/departure times
// of one trip. Empty times are filled from their neighbours (interpolating
// between timepoints), and times that go backwards are clamped.
func (b *builder) resolveTimes(group []stopRow) (stops, arr, dep []int32, ok bool) {
	n := len(group)
	if n < 2 {
		return nil, nil, nil, false
	}
	stops = make([]int32, n)
	arr = make([]int32, n)
	dep = make([]int32, n)
	for i, r := range group {
		stops[i], arr[i], dep[i] = r.stop, r.arr, r.dep
	}
	for i := range arr {
		if arr[i] < 0 {
			arr[i] = dep[i]
		}
		if dep[i] < 0 {
			dep[i] = arr[i]
		}
	}
	for i := 0; i < n; i++ {
		if arr[i] >= 0 {
			continue
		}
		// arr[i-1] is known here because we fill left to right.
		j := i + 1
		for j < n && arr[j] < 0 {
			j++
		}
		if i == 0 || j == n {
			return nil, nil, nil, false
		}
		a := i - 1
		t := dep[a] + int32(int64(arr[j]-dep[a])*int64(i-a)/int64(j-a))
		arr[i], dep[i] = t, t
	}
	for i := 0; i < n; i++ {
		if i > 0 && arr[i] < dep[i-1] {
			arr[i] = dep[i-1]
			b.count("times that went backwards were clamped")
		}
		if dep[i] < arr[i] {
			dep[i] = arr[i]
			b.count("times that went backwards were clamped")
		}
	}
	return stops, arr, dep, true
}

// csvFile is a streaming reader for one GTFS table. Columns are found by
// header name, so column order and extra columns do not matter.
type csvFile struct {
	f   *os.File
	col map[string]int
	rec []string
}

func openCSV(path string) (*csvFile, *csv.Reader, error) {
	f, err := os.Open(path)
	if err != nil {
		return nil, nil, err
	}
	r := csv.NewReader(f)
	r.ReuseRecord = true
	r.FieldsPerRecord = -1
	r.LazyQuotes = true
	header, err := r.Read()
	if err != nil {
		f.Close()
		return nil, nil, fmt.Errorf("%s: reading header: %w", path, err)
	}
	col := make(map[string]int, len(header))
	for i, h := range header {
		col[strings.TrimSpace(strings.TrimPrefix(h, "\ufeff"))] = i
	}
	return &csvFile{f: f, col: col}, r, nil
}

func (c *csvFile) get(name string) string {
	i, ok := c.col[name]
	if !ok || i >= len(c.rec) {
		return ""
	}
	return strings.TrimSpace(c.rec[i])
}

// eachRow calls fn for every data row of a GTFS table.
func eachRow(path string, fn func(c *csvFile) error) error {
	c, r, err := openCSV(path)
	if err != nil {
		return err
	}
	defer c.f.Close()
	for {
		rec, err := r.Read()
		if err == io.EOF {
			return nil
		}
		if err != nil {
			return fmt.Errorf("%s: %w", path, err)
		}
		c.rec = rec
		if err := fn(c); err != nil {
			return fmt.Errorf("%s: %w", path, err)
		}
	}
}

func exists(path string) bool {
	_, err := os.Stat(path)
	return err == nil
}

// parseGTFSTime parses "HH:MM:SS" (hours may be 24 or more) into seconds after midnight.
func parseGTFSTime(s string) (int32, bool) {
	parts := strings.Split(s, ":")
	if len(parts) != 3 {
		return 0, false
	}
	h, e1 := strconv.Atoi(parts[0])
	m, e2 := strconv.Atoi(parts[1])
	sec, e3 := strconv.Atoi(parts[2])
	if e1 != nil || e2 != nil || e3 != nil || h < 0 || m < 0 || m > 59 || sec < 0 || sec > 59 {
		return 0, false
	}
	return int32(h*3600 + m*60 + sec), true
}

// parseGTFSDate parses YYYYMMDD into a day number (days since 1970-01-01).
func parseGTFSDate(s string) (int32, error) {
	t, err := time.Parse("20060102", s)
	if err != nil {
		return 0, err
	}
	return int32(dayNumber(t)), nil
}

// dayNumber returns the number of days since 1970-01-01 for t's calendar date.
func dayNumber(t time.Time) int64 {
	return t.UTC().Unix() / daySeconds
}

// weekdayOf returns 0 (Sunday) to 6 for a day number. 1970-01-01 was a Thursday.
func weekdayOf(d int32) int {
	return int(((int64(d)+4)%7 + 7) % 7)
}
