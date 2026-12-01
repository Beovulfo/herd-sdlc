package planner

import (
	"bufio"
	"cmp"
	"encoding/csv"
	"errors"
	"fmt"
	"io"
	"math"
	"os"
	"path/filepath"
	"slices"
	"strconv"
	"strings"
	"time"
)

// Options controls loading.
type Options struct {
	// MaxWalkM is the largest straight-line distance in metres between two
	// stops for a walking transfer. Zero means DefaultMaxWalkM; negative
	// disables walking transfers.
	MaxWalkM float64
}

// LoadReport says what was loaded and what was skipped.
type LoadReport struct {
	Stops, Routes, Services int
	Trips                   int // runs, after expanding frequencies.txt
	StopTimes               int
	Connections             int
	FeedFrom, FeedTo        string
	SkippedRows             int // stop_times/frequencies rows naming an unknown trip or stop
	SkippedTrips            int // trips with no usable times (missing, unordered, reversed, or one stop)
	UnknownServiceTrips     int // trips whose service_id has no calendar entry
	Elapsed                 time.Duration
}

// Load reads a GTFS feed directory: stops.txt, trips.txt and stop_times.txt
// are required; routes.txt, calendar.txt, calendar_dates.txt and
// frequencies.txt are optional (at least one calendar file is needed).
func Load(dir string, opt Options) (*Network, *LoadReport, error) {
	start := time.Now()
	if opt.MaxWalkM == 0 {
		opt.MaxWalkM = DefaultMaxWalkM
	}
	l := &loader{
		dir: dir,
		n:   &Network{stopByID: map[string]int32{}, stopsByName: map[string][]int32{}},
		rep: &LoadReport{},
	}
	steps := []func() error{l.readStops, l.readRoutes, l.readCalendar, l.readTrips, l.readStopTimes, l.readFrequencies}
	for _, step := range steps {
		if err := step(); err != nil {
			return nil, nil, err
		}
	}
	n := l.n
	n.buildConnections()
	n.footOff, n.footTo, n.footSec = buildFootpaths(n.Stops, opt.MaxWalkM)
	n.computeComponents()

	rep := l.rep
	for i := range n.Trips {
		if n.Trips[i].End > n.Trips[i].Off {
			rep.Trips++
		}
	}
	rep.Stops, rep.Routes, rep.Services, rep.Connections = len(n.Stops), len(n.Routes), len(n.services), len(n.conns)
	rep.FeedFrom, rep.FeedTo = FormatDate(n.feedFirst), FormatDate(n.feedFirst+n.feedDays-1)
	rep.Elapsed = time.Since(start)
	return n, rep, nil
}

type loader struct {
	dir      string
	n        *Network
	rep      *LoadReport
	routeIdx map[string]int32
	svcIdx   map[string]int32
	tripIdx  map[string]int32
}

// table is an open CSV file with its header resolved to column indices.
type table struct {
	name string
	r    *csv.Reader
	col  map[string]int
}

// withTable opens a GTFS file, reads its header and calls fn. A missing
// optional file is not an error; fn is then not called.
func (l *loader) withTable(name string, required bool, fn func(t *table) error) error {
	f, err := os.Open(filepath.Join(l.dir, name))
	if err != nil {
		if !required && errors.Is(err, os.ErrNotExist) {
			return nil
		}
		return fmt.Errorf("%s: %w", name, err)
	}
	defer f.Close()
	r := csv.NewReader(bufio.NewReaderSize(f, 1<<20))
	r.ReuseRecord = true
	r.LazyQuotes = true
	r.FieldsPerRecord = -1
	hdr, err := r.Read()
	if err != nil {
		return fmt.Errorf("%s: reading header: %w", name, err)
	}
	t := &table{name: name, r: r, col: map[string]int{}}
	for i, h := range hdr {
		t.col[strings.TrimSpace(strings.TrimPrefix(h, "\ufeff"))] = i
	}
	return fn(t)
}

// index returns the column numbers of the named columns, which must exist.
func (t *table) index(names ...string) ([]int, error) {
	out := make([]int, len(names))
	for i, n := range names {
		j, ok := t.col[n]
		if !ok {
			return nil, fmt.Errorf("%s: missing column %q", t.name, n)
		}
		out[i] = j
	}
	return out, nil
}

// optIndex returns the column number of an optional column, or -1.
func (t *table) optIndex(name string) int {
	if j, ok := t.col[name]; ok {
		return j
	}
	return -1
}

// each calls fn for every data row. rec is reused between calls.
func (t *table) each(fn func(rec []string) error) error {
	for {
		rec, err := t.r.Read()
		if err != nil {
			if err == io.EOF {
				return nil
			}
			return fmt.Errorf("%s: %w", t.name, err)
		}
		if err := fn(rec); err != nil {
			return fmt.Errorf("%s: %w", t.name, err)
		}
	}
}

func at(rec []string, i int) string {
	if i < 0 || i >= len(rec) {
		return ""
	}
	return strings.TrimSpace(rec[i])
}

func parseGTFSDate(s string) (int32, error) {
	t, err := time.Parse("20060102", s)
	if err != nil {
		return 0, fmt.Errorf("bad date %q: want YYYYMMDD", s)
	}
	return int32(t.Unix() / secondsPerDay), nil
}

func (l *loader) readStops() error {
	n := l.n
	return l.withTable("stops.txt", true, func(t *table) error {
		c, err := t.index("stop_id", "stop_lat", "stop_lon")
		if err != nil {
			return err
		}
		nameCol := t.optIndex("stop_name")
		return t.each(func(rec []string) error {
			id := at(rec, c[0])
			if id == "" {
				return nil
			}
			if _, dup := n.stopByID[id]; dup {
				return nil
			}
			lat, err1 := strconv.ParseFloat(at(rec, c[1]), 64)
			lon, err2 := strconv.ParseFloat(at(rec, c[2]), 64)
			if err1 != nil || err2 != nil {
				return fmt.Errorf("stop %s: invalid coordinates", id)
			}
			name := at(rec, nameCol)
			if name == "" {
				name = id
			}
			idx := int32(len(n.Stops))
			n.Stops = append(n.Stops, Stop{ID: id, Name: name, Lat: lat, Lon: lon})
			n.stopByID[id] = idx
			key := strings.ToLower(name)
			n.stopsByName[key] = append(n.stopsByName[key], idx)
			return nil
		})
	})
}

func (l *loader) readRoutes() error {
	l.routeIdx = map[string]int32{}
	return l.withTable("routes.txt", false, func(t *table) error {
		c, err := t.index("route_id")
		if err != nil {
			return err
		}
		short, long := t.optIndex("route_short_name"), t.optIndex("route_long_name")
		return t.each(func(rec []string) error {
			id := at(rec, c[0])
			if _, dup := l.routeIdx[id]; dup {
				return nil
			}
			l.routeIdx[id] = int32(len(l.n.Routes))
			l.n.Routes = append(l.n.Routes, Route{ID: id, ShortName: at(rec, short), LongName: at(rec, long)})
			return nil
		})
	})
}

// route returns the index of a route, creating it if routes.txt lacks it.
func (l *loader) route(id string) int32 {
	if i, ok := l.routeIdx[id]; ok {
		return i
	}
	i := int32(len(l.n.Routes))
	l.routeIdx[id] = i
	l.n.Routes = append(l.n.Routes, Route{ID: id, ShortName: id})
	return i
}

type calRow struct {
	svc        string
	weekdays   [7]bool // indexed by time.Weekday
	start, end int32
}

type exceptionRow struct {
	svc string
	day int32
	add bool
}

var weekdayColumns = [7]string{"sunday", "monday", "tuesday", "wednesday", "thursday", "friday", "saturday"}

// readCalendar builds one bitset per service over the feed's date range.
func (l *loader) readCalendar() error {
	var cals []calRow
	var exs []exceptionRow
	err := l.withTable("calendar.txt", false, func(t *table) error {
		c, err := t.index("service_id", "start_date", "end_date")
		if err != nil {
			return err
		}
		var wdCol [7]int
		for wd, name := range weekdayColumns {
			j, err := t.index(name)
			if err != nil {
				return err
			}
			wdCol[wd] = j[0]
		}
		return t.each(func(rec []string) error {
			r := calRow{svc: at(rec, c[0])}
			for wd := range wdCol {
				r.weekdays[wd] = at(rec, wdCol[wd]) == "1"
			}
			var err error
			if r.start, err = parseGTFSDate(at(rec, c[1])); err != nil {
				return fmt.Errorf("service %s: %w", r.svc, err)
			}
			if r.end, err = parseGTFSDate(at(rec, c[2])); err != nil {
				return fmt.Errorf("service %s: %w", r.svc, err)
			}
			cals = append(cals, r)
			return nil
		})
	})
	if err != nil {
		return err
	}
	err = l.withTable("calendar_dates.txt", false, func(t *table) error {
		c, err := t.index("service_id", "date", "exception_type")
		if err != nil {
			return err
		}
		return t.each(func(rec []string) error {
			d, err := parseGTFSDate(at(rec, c[1]))
			if err != nil {
				return err
			}
			exs = append(exs, exceptionRow{svc: at(rec, c[0]), day: d, add: at(rec, c[2]) == "1"})
			return nil
		})
	})
	if err != nil {
		return err
	}
	if len(cals) == 0 && len(exs) == 0 {
		return errors.New("no calendar: need calendar.txt or calendar_dates.txt")
	}

	first, last := int32(math.MaxInt32), int32(math.MinInt32)
	for _, c := range cals {
		first, last = min(first, c.start), max(last, c.end)
	}
	for _, e := range exs {
		first, last = min(first, e.day), max(last, e.day)
	}
	if first > last {
		return errors.New("calendar: no service dates")
	}
	n := l.n
	n.feedFirst = first
	n.feedDays = last - first + 1
	words := (int(n.feedDays) + 63) / 64

	l.svcIdx = map[string]int32{}
	svc := func(id string) int32 {
		if i, ok := l.svcIdx[id]; ok {
			return i
		}
		i := int32(len(n.services))
		l.svcIdx[id] = i
		n.services = append(n.services, make([]uint64, words))
		return i
	}
	setDay := func(bits []uint64, day int32, on bool) {
		i := day - first
		if on {
			bits[i>>6] |= 1 << (uint(i) & 63)
		} else {
			bits[i>>6] &^= 1 << (uint(i) & 63)
		}
	}
	for _, c := range cals {
		bits := n.services[svc(c.svc)]
		wd := time.Unix(int64(c.start)*secondsPerDay, 0).UTC().Weekday()
		for d := c.start; d <= c.end; d++ {
			if c.weekdays[wd] {
				setDay(bits, d, true)
			}
			wd = (wd + 1) % 7
		}
	}
	for _, e := range exs {
		setDay(n.services[svc(e.svc)], e.day, e.add)
	}
	return nil
}

func (l *loader) readTrips() error {
	l.tripIdx = map[string]int32{}
	return l.withTable("trips.txt", true, func(t *table) error {
		c, err := t.index("route_id", "service_id", "trip_id")
		if err != nil {
			return err
		}
		headsign := t.optIndex("trip_headsign")
		return t.each(func(rec []string) error {
			id := at(rec, c[2])
			if id == "" {
				return nil
			}
			if _, dup := l.tripIdx[id]; dup {
				return fmt.Errorf("duplicate trip_id %q", id)
			}
			svc, ok := l.svcIdx[at(rec, c[1])]
			if !ok {
				svc = -1
				l.rep.UnknownServiceTrips++
			}
			l.tripIdx[id] = int32(len(l.n.Trips))
			l.n.Trips = append(l.n.Trips, Trip{
				ID:       id,
				Route:    l.route(at(rec, c[0])),
				Service:  svc,
				Headsign: at(rec, headsign),
			})
			return nil
		})
	})
}

type rawStopTime struct{ trip, seq, stop, arr, dep int32 }

// readStopTimes stores the stop times of every trip in order. A trip is kept
// only if its times are non-decreasing and it has at least two stops.
func (l *loader) readStopTimes() error {
	n := l.n
	bad := make([]bool, len(n.Trips))
	var raw []rawStopTime
	err := l.withTable("stop_times.txt", true, func(t *table) error {
		c, err := t.index("trip_id", "stop_id", "stop_sequence", "arrival_time", "departure_time")
		if err != nil {
			return err
		}
		return t.each(func(rec []string) error {
			ti, okT := l.tripIdx[at(rec, c[0])]
			si, okS := n.stopByID[at(rec, c[1])]
			if !okT || !okS {
				l.rep.SkippedRows++
				return nil
			}
			seq, err := strconv.Atoi(at(rec, c[2]))
			if err != nil {
				return fmt.Errorf("trip %s: bad stop_sequence %q", n.Trips[ti].ID, at(rec, c[2]))
			}
			a, d := at(rec, c[3]), at(rec, c[4])
			if a == "" && d == "" {
				bad[ti] = true
				return nil
			}
			if a == "" {
				a = d
			}
			if d == "" {
				d = a
			}
			arr, err := ParseClock(a)
			if err != nil {
				return fmt.Errorf("trip %s: %w", n.Trips[ti].ID, err)
			}
			dep, err := ParseClock(d)
			if err != nil {
				return fmt.Errorf("trip %s: %w", n.Trips[ti].ID, err)
			}
			raw = append(raw, rawStopTime{ti, int32(seq), si, arr, dep})
			return nil
		})
	})
	if err != nil {
		return err
	}
	slices.SortFunc(raw, func(x, y rawStopTime) int {
		if c := cmp.Compare(x.trip, y.trip); c != 0 {
			return c
		}
		return cmp.Compare(x.seq, y.seq)
	})
	for i := 0; i < len(raw); {
		j := i + 1
		for j < len(raw) && raw[j].trip == raw[i].trip {
			j++
		}
		ti := raw[i].trip
		g := raw[i:j]
		i = j
		if bad[ti] || !validSequence(g) {
			continue
		}
		n.Trips[ti].Off = int32(len(n.stopSeq))
		for _, r := range g {
			n.stopSeq = append(n.stopSeq, r.stop)
			n.arrT = append(n.arrT, r.arr)
			n.depT = append(n.depT, r.dep)
		}
		n.Trips[ti].End = int32(len(n.stopSeq))
		l.rep.StopTimes += len(g)
	}
	raw = nil
	for i := range n.Trips {
		if n.Trips[i].End == 0 {
			l.rep.SkippedTrips++
		}
	}
	return nil
}

func validSequence(g []rawStopTime) bool {
	if len(g) < 2 {
		return false
	}
	for k, r := range g {
		if r.dep < r.arr {
			return false
		}
		if k+1 < len(g) && g[k+1].arr < r.dep {
			return false
		}
	}
	return true
}

type freqRow struct{ start, end, headway int32 }

// readFrequencies expands headway-based trips into one run per departure. The
// template trip is then disabled. Each run's times are the template's times
// shifted so that its first departure falls on the scheduled start time.
func (l *loader) readFrequencies() error {
	n := l.n
	freqs := map[int32][]freqRow{}
	err := l.withTable("frequencies.txt", false, func(t *table) error {
		c, err := t.index("trip_id", "start_time", "end_time", "headway_secs")
		if err != nil {
			return err
		}
		return t.each(func(rec []string) error {
			ti, ok := l.tripIdx[at(rec, c[0])]
			if !ok {
				l.rep.SkippedRows++
				return nil
			}
			s, err1 := ParseClock(at(rec, c[1]))
			e, err2 := ParseClock(at(rec, c[2]))
			h, err3 := strconv.Atoi(at(rec, c[3]))
			if err := errors.Join(err1, err2); err != nil {
				return fmt.Errorf("trip %s: %w", n.Trips[ti].ID, err)
			}
			if err3 != nil || h <= 0 {
				return fmt.Errorf("trip %s: headway_secs must be a positive integer", n.Trips[ti].ID)
			}
			if e > s {
				freqs[ti] = append(freqs[ti], freqRow{s, e, int32(h)})
			}
			return nil
		})
	})
	if err != nil {
		return err
	}
	keys := make([]int32, 0, len(freqs))
	for ti := range freqs {
		keys = append(keys, ti)
	}
	slices.Sort(keys)
	for _, ti := range keys {
		t := n.Trips[ti]
		if t.End-t.Off < 2 {
			continue
		}
		base := n.depT[t.Off]
		for _, f := range freqs[ti] {
			for s := f.start; s < f.end; s += f.headway {
				shift := s - base
				run := Trip{
					ID:       fmt.Sprintf("%s@%d", t.ID, s),
					Route:    t.Route,
					Service:  t.Service,
					Headsign: t.Headsign,
					Off:      int32(len(n.stopSeq)),
				}
				for p := t.Off; p < t.End; p++ {
					n.stopSeq = append(n.stopSeq, n.stopSeq[p])
					n.depT = append(n.depT, n.depT[p]+shift)
					n.arrT = append(n.arrT, n.arrT[p]+shift)
				}
				run.End = int32(len(n.stopSeq))
				n.Trips = append(n.Trips, run)
			}
		}
		n.Trips[ti].Off, n.Trips[ti].End = 0, 0
	}
	return nil
}

// buildConnections lists every hop of every trip, sorted for CSA.
func (n *Network) buildConnections() {
	total := 0
	for _, t := range n.Trips {
		if t.End-t.Off >= 2 {
			total += int(t.End - t.Off - 1)
		}
	}
	n.conns = make([]connection, 0, total)
	for ti, t := range n.Trips {
		for p := t.Off; p+1 < t.End; p++ {
			n.conns = append(n.conns, connection{
				From: n.stopSeq[p], To: n.stopSeq[p+1],
				Dep: n.depT[p], Arr: n.arrT[p+1],
				Trip: int32(ti), Pos: p,
			})
		}
	}
	slices.SortFunc(n.conns, func(a, b connection) int {
		if c := cmp.Compare(a.Dep, b.Dep); c != 0 {
			return c
		}
		if c := cmp.Compare(a.Trip, b.Trip); c != 0 {
			return c
		}
		return cmp.Compare(a.Pos, b.Pos)
	})
}
