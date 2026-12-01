package main

// Reading a GTFS feed (directory or .zip) into a Network.

import (
	"archive/zip"
	"encoding/csv"
	"errors"
	"fmt"
	"io"
	"io/fs"
	"math"
	"os"
	"path"
	"slices"
	"strconv"
	"strings"
	"time"
	_ "time/tzdata"
)

// Options control how the network is built.
type Options struct {
	MinChange  int     // seconds needed to change buses
	WalkRadius float64 // metres; 0 = only walk where the feed says so
	WalkSpeed  float64 // metres per second
}

type table struct {
	r    *csv.Reader
	cols map[string]int
	rec  []string
	name string
	line int
}

// get returns a column of the current row, or "" if the column is absent.
func (t *table) get(col string) string {
	i, ok := t.cols[col]
	if !ok || i >= len(t.rec) {
		return ""
	}
	return strings.TrimSpace(t.rec[i])
}

// each calls fn for every row of a file. A missing optional file is not an error.
func each(fsys fs.FS, name string, required []string, optional bool, fn func(*table) error) error {
	f, err := fsys.Open(name)
	if errors.Is(err, fs.ErrNotExist) && optional {
		return nil
	}
	if err != nil {
		return fmt.Errorf("cannot read %s: %w", name, err)
	}
	defer f.Close()
	r := csv.NewReader(f)
	r.FieldsPerRecord = -1
	r.ReuseRecord = true
	r.LazyQuotes = true
	head, err := r.Read()
	if err != nil {
		return fmt.Errorf("%s: no header row: %w", name, err)
	}
	t := &table{r: r, cols: map[string]int{}, name: name, line: 1}
	for i, h := range head {
		t.cols[strings.TrimSpace(strings.TrimPrefix(h, "\ufeff"))] = i
	}
	for _, c := range required {
		if _, ok := t.cols[c]; !ok {
			return fmt.Errorf("%s: missing column %q", name, c)
		}
	}
	for {
		rec, err := r.Read()
		if err == io.EOF {
			return nil
		}
		if err != nil {
			return fmt.Errorf("%s: %w", name, err)
		}
		t.rec = rec
		t.line++
		if err := fn(t); err != nil {
			return fmt.Errorf("%s line %d: %w", name, t.line, err)
		}
	}
}

// parseTime reads H:MM[:SS]; hours may exceed 23 (service running past midnight).
func parseTime(s string) (int32, error) {
	p := strings.Split(s, ":")
	if len(p) < 2 || len(p) > 3 {
		return 0, fmt.Errorf("bad time %q", s)
	}
	var v [3]int
	for i, x := range p {
		n, err := strconv.Atoi(x)
		if err != nil || n < 0 || (i > 0 && n > 59) || n > 24*14 {
			return 0, fmt.Errorf("bad time %q", s)
		}
		v[i] = n
	}
	return int32(v[0]*3600 + v[1]*60 + v[2]), nil
}

type rawStopTime struct {
	seq             int
	stop            int32
	arr, dep        int32 // -1 = not given
	noBoard, noExit bool
	dist            float64
}

// Load reads a feed from a directory or a zip file.
func Load(feed string, opt Options) (*Network, error) {
	info, err := os.Stat(feed)
	if err != nil {
		return nil, err
	}
	var fsys fs.FS
	if info.IsDir() {
		fsys = os.DirFS(feed)
	} else {
		z, err := zip.OpenReader(feed)
		if err != nil {
			return nil, fmt.Errorf("%s is neither a folder nor a zip file: %w", feed, err)
		}
		defer z.Close()
		fsys = z
		// Some zips wrap everything in one folder.
		for _, f := range z.File {
			if path.Base(f.Name) == "stops.txt" && path.Dir(f.Name) != "." {
				if fsys, err = fs.Sub(z, path.Dir(f.Name)); err != nil {
					return nil, err
				}
				break
			}
		}
	}
	return loadFS(fsys, opt)
}

func loadFS(fsys fs.FS, opt Options) (*Network, error) {
	if opt.WalkSpeed <= 0 {
		opt.WalkSpeed = 1.2
	}
	n := &Network{opt: opt, stopIdx: map[string]int32{}, loc: time.UTC}
	var parents []string

	err := each(fsys, "stops.txt", []string{"stop_id"}, false, func(t *table) error {
		id := strings.Clone(t.get("stop_id"))
		if id == "" {
			return nil
		}
		if _, dup := n.stopIdx[id]; dup {
			return fmt.Errorf("duplicate stop_id %q", id)
		}
		s := Stop{ID: id, Name: strings.Clone(t.get("stop_name")), Lat: math.NaN(), Lon: math.NaN()}
		lat, e1 := strconv.ParseFloat(t.get("stop_lat"), 64)
		lon, e2 := strconv.ParseFloat(t.get("stop_lon"), 64)
		if e1 == nil && e2 == nil {
			s.Lat, s.Lon = lat, lon
		}
		if s.Name == "" {
			s.Name = id
		}
		s.station = t.get("location_type") == "1"
		s.boardable = t.get("location_type") == "" || t.get("location_type") == "0"
		n.stopIdx[id] = int32(len(n.Stops))
		n.Stops = append(n.Stops, s)
		parents = append(parents, strings.Clone(t.get("parent_station")))
		return nil
	})
	if err != nil {
		return nil, err
	}
	for i := range n.Stops {
		n.Stops[i].parent = -1
		if p, ok := n.stopIdx[parents[i]]; ok {
			n.Stops[i].parent = p
		}
	}

	err = each(fsys, "agency.txt", nil, true, func(t *table) error {
		if tz := t.get("agency_timezone"); tz != "" && n.loc == time.UTC {
			l, err := time.LoadLocation(tz)
			if err != nil {
				return fmt.Errorf("unknown agency_timezone %q", tz)
			}
			n.loc = l
		}
		return nil
	})
	if err != nil {
		return nil, err
	}

	routeName := map[string]string{}
	err = each(fsys, "routes.txt", []string{"route_id"}, false, func(t *table) error {
		name := t.get("route_short_name")
		if name == "" {
			name = t.get("route_long_name")
		}
		if name == "" {
			name = t.get("route_id")
		}
		routeName[strings.Clone(t.get("route_id"))] = strings.Clone(name)
		return nil
	})
	if err != nil {
		return nil, err
	}

	if err := n.loadCalendar(fsys); err != nil {
		return nil, err
	}

	type rawTrip struct {
		id, route, headsign string
		service             int32
		times               []rawStopTime
	}
	var trips []rawTrip
	tripIdx := map[string]int32{}
	err = each(fsys, "trips.txt", []string{"trip_id", "route_id"}, false, func(t *table) error {
		id := strings.Clone(t.get("trip_id"))
		if _, dup := tripIdx[id]; dup {
			return fmt.Errorf("duplicate trip_id %q", id)
		}
		route, ok := routeName[t.get("route_id")]
		if !ok {
			return fmt.Errorf("trip %q uses unknown route %q", id, t.get("route_id"))
		}
		tr := rawTrip{id: id, route: route, headsign: strings.Clone(t.get("trip_headsign")), service: -1}
		if n.hasCalendar {
			tr.service = n.service(t.get("service_id"))
		}
		tripIdx[id] = int32(len(trips))
		trips = append(trips, tr)
		return nil
	})
	if err != nil {
		return nil, err
	}

	skippedRows := 0
	err = each(fsys, "stop_times.txt", []string{"trip_id", "stop_sequence", "stop_id"}, false, func(t *table) error {
		ti, ok := tripIdx[t.get("trip_id")]
		if !ok {
			return fmt.Errorf("unknown trip_id %q", t.get("trip_id"))
		}
		if t.get("stop_id") == "" { // on-demand (flex) zones have no stop
			skippedRows++
			return nil
		}
		stop, ok := n.stopIdx[t.get("stop_id")]
		if !ok {
			return fmt.Errorf("unknown stop_id %q", t.get("stop_id"))
		}
		seq, err := strconv.Atoi(t.get("stop_sequence"))
		if err != nil {
			return fmt.Errorf("bad stop_sequence %q", t.get("stop_sequence"))
		}
		st := rawStopTime{seq: seq, stop: stop, arr: -1, dep: -1, dist: math.NaN(),
			noBoard: t.get("pickup_type") == "1", noExit: t.get("drop_off_type") == "1"}
		if s := t.get("arrival_time"); s != "" {
			if st.arr, err = parseTime(s); err != nil {
				return err
			}
		}
		if s := t.get("departure_time"); s != "" {
			if st.dep, err = parseTime(s); err != nil {
				return err
			}
		}
		if d, err := strconv.ParseFloat(t.get("shape_dist_traveled"), 64); err == nil {
			st.dist = d
		}
		trips[ti].times = append(trips[ti].times, st)
		return nil
	})
	if err != nil {
		return nil, err
	}
	if skippedRows > 0 {
		n.warnf("%d stop_times rows without a stop_id (on-demand zones) were ignored", skippedRows)
	}

	type freq struct{ start, end, headway int32 }
	freqs := map[int32][]freq{}
	err = each(fsys, "frequencies.txt", []string{"trip_id", "start_time", "end_time", "headway_secs"}, true, func(t *table) error {
		ti, ok := tripIdx[t.get("trip_id")]
		if !ok {
			return fmt.Errorf("unknown trip_id %q", t.get("trip_id"))
		}
		a, e1 := parseTime(t.get("start_time"))
		b, e2 := parseTime(t.get("end_time"))
		h, e3 := strconv.Atoi(t.get("headway_secs"))
		if e1 != nil || e2 != nil || e3 != nil || h <= 0 {
			return errors.New("bad frequency row")
		}
		if t.get("exact_times") != "1" {
			n.approximate = true
		}
		freqs[ti] = append(freqs[ti], freq{a, b, int32(h)})
		return nil
	})
	if err != nil {
		return nil, err
	}

	orphans := 0
	for i := range trips {
		if s := trips[i].service; s >= 0 && n.services[s].start == 0 && len(n.services[s].exceptions) == 0 {
			orphans++
		}
	}
	if orphans > 0 {
		n.warnf("%d trips have a service_id that is in neither calendar.txt nor calendar_dates.txt, so they never run", orphans)
	}

	b := newBuilder(n)
	bad, firstBad := 0, ""
	for ti := range trips {
		tr := &trips[ti]
		st := tr.times
		tr.times = nil
		if len(st) < 2 {
			continue
		}
		slices.SortFunc(st, func(a, b rawStopTime) int { return a.seq - b.seq })
		if err := fillTimes(st); err != nil {
			bad++
			if firstBad == "" {
				firstBad = fmt.Sprintf("%q: %v", tr.id, err)
			}
			continue
		}
		stops := make([]int32, len(st))
		flags := make([]byte, len(st))
		times := make([]stopTime, len(st))
		for i, s := range st {
			stops[i] = s.stop
			if s.noBoard {
				flags[i] |= noBoard
			}
			if s.noExit {
				flags[i] |= noExit
			}
			times[i] = stopTime{s.arr, s.dep}
		}
		info := tripInfo{route: tr.route, headsign: tr.headsign, service: tr.service}
		fq, isFreq := freqs[int32(ti)]
		if !isFreq {
			b.add(stops, flags, info, times)
			continue
		}
		base := times[0].dep
		for _, f := range fq {
			for start := f.start; start < f.end; start += f.headway {
				shifted := make([]stopTime, len(times))
				for i, x := range times {
					shifted[i] = stopTime{x.arr - base + start, x.dep - base + start}
					// The first arrival may precede the first departure.
					shifted[i].arr = max(shifted[i].arr, 0)
				}
				b.add(stops, flags, info, shifted)
			}
		}
	}
	if bad > 0 {
		n.warnf("%d trips with unusable times were ignored (first: %s)", bad, firstBad)
	}
	b.finish()

	if err := n.buildFootpaths(fsys); err != nil {
		return nil, err
	}
	return n, nil
}

// fillTimes completes missing times (GTFS only requires them at timing points)
// and rejects trips that go back in time.
func fillTimes(st []rawStopTime) error {
	for i := range st {
		if st[i].arr < 0 {
			st[i].arr = st[i].dep
		}
		if st[i].dep < 0 {
			st[i].dep = st[i].arr
		}
	}
	if st[0].arr < 0 || st[len(st)-1].arr < 0 {
		return errors.New("first or last stop has no time")
	}
	last := 0
	for i := 1; i < len(st); i++ {
		if st[i].arr < 0 {
			continue
		}
		if gap := i - last; gap > 1 {
			from, to := st[last], st[i]
			byDist := to.dist > from.dist
			for k := last + 1; k < i; k++ {
				byDist = byDist && st[k].dist >= st[k-1].dist && st[k].dist <= to.dist
			}
			for k := last + 1; k < i; k++ {
				frac := float64(k-last) / float64(gap)
				if byDist {
					frac = (st[k].dist - from.dist) / (to.dist - from.dist)
				}
				v := from.dep + int32(math.Round(frac*float64(to.arr-from.dep)))
				st[k].arr, st[k].dep = v, v
			}
		}
		last = i
	}
	for i := range st {
		if st[i].dep < st[i].arr || (i > 0 && st[i].arr < st[i-1].dep) {
			return fmt.Errorf("time goes backwards at stop_sequence %d", st[i].seq)
		}
	}
	return nil
}
