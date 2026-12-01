package main

// Reading a GTFS feed (folder or .zip) into a Network.

import (
	"archive/zip"
	"bufio"
	"encoding/csv"
	"errors"
	"fmt"
	"io"
	"io/fs"
	"os"
	"path"
	"sort"
	"strconv"
	"strings"
	"time"
	_ "time/tzdata"
)

// table calls fn for every row; get returns a column by name ("" if absent).
func table(fsys fs.FS, name string, required []string, fn func(get func(string) string) error) error {
	f, err := fsys.Open(name)
	if err != nil {
		return err
	}
	defer f.Close()
	br := bufio.NewReaderSize(f, 1<<20)
	if b, _ := br.Peek(3); string(b) == "\xef\xbb\xbf" {
		br.Discard(3)
	}
	r := csv.NewReader(br)
	r.ReuseRecord = true
	r.FieldsPerRecord = -1
	r.TrimLeadingSpace = true
	head, err := r.Read()
	if err != nil {
		return fmt.Errorf("%s: %w", name, err)
	}
	cols := map[string]int{}
	for i, h := range head {
		cols[strings.TrimSpace(h)] = i
	}
	for _, c := range required {
		if _, ok := cols[c]; !ok {
			return fmt.Errorf("%s: missing column %q", name, c)
		}
	}
	var rec []string
	get := func(c string) string {
		if i, ok := cols[c]; ok && i < len(rec) {
			return strings.TrimSpace(rec[i])
		}
		return ""
	}
	for {
		rec, err = r.Read()
		if err == io.EOF {
			return nil
		}
		if err == nil {
			err = fn(get)
		}
		if err != nil {
			line, _ := r.FieldPos(0)
			return fmt.Errorf("%s line %d: %w", name, line, err)
		}
	}
}

func optional(err error) error {
	if errors.Is(err, fs.ErrNotExist) {
		return nil
	}
	return err
}

// parseTime reads H:MM[:SS]; hours may exceed 23. Empty gives -1.
func parseTime(s string) (int32, error) {
	if s == "" {
		return -1, nil
	}
	p := strings.Split(s, ":")
	if len(p) == 2 {
		p = append(p, "0")
	}
	if len(p) == 3 {
		h, e1 := strconv.Atoi(p[0])
		m, e2 := strconv.Atoi(p[1])
		sec, e3 := strconv.Atoi(p[2])
		if e1 == nil && e2 == nil && e3 == nil && h >= 0 && h < 240 && m >= 0 && m < 60 && sec >= 0 && sec < 60 {
			return int32(h*3600 + m*60 + sec), nil
		}
	}
	return 0, fmt.Errorf("bad time %q", s)
}

type rawStopTime struct {
	seq, stop    int32
	arr, dep     int32
	pickup, drop bool
}

func openFeed(p string) (fs.FS, func(), error) {
	st, err := os.Stat(p)
	if err != nil {
		return nil, nil, err
	}
	var fsys fs.FS
	closer := func() {}
	if st.IsDir() {
		fsys = os.DirFS(p)
	} else {
		z, err := zip.OpenReader(p)
		if err != nil {
			return nil, nil, fmt.Errorf("%s: %w", p, err)
		}
		fsys, closer = z, func() { z.Close() }
	}
	// Some feeds are zipped inside a single sub-folder.
	if _, err := fs.Stat(fsys, "stops.txt"); err != nil {
		if m, _ := fs.Glob(fsys, "*/stops.txt"); len(m) == 1 {
			fsys, _ = fs.Sub(fsys, path.Dir(m[0]))
		}
	}
	return fsys, closer, nil
}

// Load reads a feed. Options control how changes between buses work.
func Load(p string, opt Options) (*Network, error) {
	fsys, closer, err := openFeed(p)
	if err != nil {
		return nil, err
	}
	defer closer()
	n := &Network{stopIdx: map[string]int32{}, loc: time.UTC}

	err = optional(table(fsys, "agency.txt", nil, func(g func(string) string) error {
		if tz := g("agency_timezone"); tz != "" && n.loc == time.UTC {
			l, err := time.LoadLocation(tz)
			if err != nil {
				return err
			}
			n.loc = l
		}
		return nil
	}))
	if err != nil {
		return nil, err
	}

	err = table(fsys, "stops.txt", []string{"stop_id"}, func(g func(string) string) error {
		id := g("stop_id")
		if _, dup := n.stopIdx[id]; dup {
			return fmt.Errorf("duplicate stop_id %q", id)
		}
		lat, e1 := strconv.ParseFloat(g("stop_lat"), 64)
		lon, e2 := strconv.ParseFloat(g("stop_lon"), 64)
		n.stopIdx[id] = int32(len(n.Stops))
		n.Stops = append(n.Stops, Stop{ID: id, Name: g("stop_name"), Parent: g("parent_station"),
			Lat: lat, Lon: lon, HasPos: e1 == nil && e2 == nil})
		return nil
	})
	if err != nil {
		return nil, err
	}

	routes := map[string]string{}
	err = table(fsys, "routes.txt", []string{"route_id"}, func(g func(string) string) error {
		name := g("route_short_name")
		if name == "" {
			name = g("route_long_name")
		}
		if name == "" {
			name = g("route_id")
		}
		routes[g("route_id")] = name
		return nil
	})
	if err != nil {
		return nil, err
	}

	// Service calendars.
	services := map[string]int32{}
	service := func(id string) int32 {
		i, ok := services[id]
		if !ok {
			i = int32(len(n.services))
			services[id] = i
			n.services = append(n.services, Service{added: map[int]bool{}})
		}
		return i
	}
	date := func(s string) (int, error) {
		t, err := time.Parse("20060102", s)
		return int(t.Unix() / 86400), err
	}
	haveCal := false
	err = table(fsys, "calendar.txt", []string{"service_id", "start_date", "end_date"}, func(g func(string) string) error {
		s := &n.services[service(g("service_id"))]
		var e1, e2 error
		s.start, e1 = date(g("start_date"))
		s.end, e2 = date(g("end_date"))
		for i, d := range []string{"sunday", "monday", "tuesday", "wednesday", "thursday", "friday", "saturday"} {
			s.weekday[i] = g(d) == "1"
		}
		return errors.Join(e1, e2)
	})
	haveCal = err == nil
	if err = optional(err); err != nil {
		return nil, err
	}
	err = table(fsys, "calendar_dates.txt", []string{"service_id", "date", "exception_type"}, func(g func(string) string) error {
		d, err := date(g("date"))
		n.services[service(g("service_id"))].added[d] = g("exception_type") == "1"
		return err
	})
	haveCal = haveCal || err == nil
	if err = optional(err); err != nil {
		return nil, err
	}
	if !haveCal {
		return nil, errors.New("feed has neither calendar.txt nor calendar_dates.txt")
	}

	type rawTrip struct {
		id, route string
		service   int32
		times     []rawStopTime
	}
	var trips []rawTrip
	tripIdx := map[string]int{}
	err = table(fsys, "trips.txt", []string{"trip_id", "route_id", "service_id"}, func(g func(string) string) error {
		id := g("trip_id")
		if _, dup := tripIdx[id]; dup {
			return fmt.Errorf("duplicate trip_id %q", id)
		}
		route, ok := routes[g("route_id")]
		if !ok {
			return fmt.Errorf("unknown route_id %q", g("route_id"))
		}
		tripIdx[id] = len(trips)
		trips = append(trips, rawTrip{id: id, route: route, service: service(g("service_id"))})
		return nil
	})
	if err != nil {
		return nil, err
	}

	bad := map[int]string{} // trip -> reason it was dropped
	unknownTrip := 0
	err = table(fsys, "stop_times.txt", []string{"trip_id", "stop_id", "stop_sequence", "arrival_time", "departure_time"}, func(g func(string) string) error {
		t, ok := tripIdx[g("trip_id")]
		if !ok {
			unknownTrip++
			return nil
		}
		stop, ok := n.stopIdx[g("stop_id")]
		if !ok {
			bad[t] = "unknown stop_id"
			return nil
		}
		seq, e0 := strconv.Atoi(g("stop_sequence"))
		arr, e1 := parseTime(g("arrival_time"))
		dep, e2 := parseTime(g("departure_time"))
		if arr < 0 {
			arr = dep
		}
		if dep < 0 {
			dep = arr
		}
		trips[t].times = append(trips[t].times, rawStopTime{int32(seq), stop, arr, dep,
			g("pickup_type") != "1", g("drop_off_type") != "1"})
		return errors.Join(e0, e1, e2)
	})
	if err != nil {
		return nil, err
	}
	if unknownTrip > 0 {
		n.warn("%d stop_times rows refer to unknown trips and were ignored", unknownTrip)
	}

	type freq struct{ start, end, headway int32 }
	freqs := map[string][]freq{}
	err = optional(table(fsys, "frequencies.txt", []string{"trip_id", "start_time", "end_time", "headway_secs"}, func(g func(string) string) error {
		s, e1 := parseTime(g("start_time"))
		e, e2 := parseTime(g("end_time"))
		h, e3 := strconv.Atoi(g("headway_secs"))
		if h <= 0 || s < 0 || e < 0 {
			return errors.Join(e1, e2, e3, errors.New("invalid frequency"))
		}
		freqs[g("trip_id")] = append(freqs[g("trip_id")], freq{s, e, int32(h)})
		return errors.Join(e1, e2, e3)
	}))
	if err != nil {
		return nil, err
	}

	b := newBuilder(n)
	reasons := map[string][]string{}
	for i := range trips {
		t := &trips[i]
		st := t.times
		t.times = nil
		sort.Slice(st, func(a, b int) bool { return st[a].seq < st[b].seq })
		reason := bad[i]
		if reason == "" {
			reason = fillTimes(st)
		}
		if reason != "" {
			reasons[reason] = append(reasons[reason], t.id)
			continue
		}
		tr := Trip{ID: t.id, Route: t.route, Service: t.service}
		for _, x := range st {
			tr.arr = append(tr.arr, x.arr)
			tr.dep = append(tr.dep, x.dep)
		}
		fq, ok := freqs[t.id]
		if !ok {
			b.add(st, tr)
			continue
		}
		// Frequency-based trip: one copy per departure.
		first := tr.dep[0]
		for _, f := range fq {
			for at := f.start; at < f.end; at += f.headway {
				c := tr
				c.arr, c.dep = make([]int32, len(st)), make([]int32, len(st))
				for k := range st {
					// arrival at the first stop may precede its departure
					c.arr[k], c.dep[k] = tr.arr[k]-first+at, tr.dep[k]-first+at
				}
				b.add(st, c)
			}
		}
	}
	for r, ids := range reasons {
		n.warn("%d trips ignored (%s), e.g. %q", len(ids), r, ids[0])
	}
	b.finish()
	if len(n.patterns) == 0 {
		return nil, errors.New("feed contains no usable trips")
	}
	if err := n.buildChanges(fsys, opt); err != nil {
		return nil, err
	}
	return n, nil
}

// fillTimes interpolates blank times and rejects impossible trips.
func fillTimes(st []rawStopTime) string {
	if len(st) < 2 {
		return "fewer than two stops"
	}
	if st[0].dep < 0 || st[len(st)-1].arr < 0 {
		return "no time at first or last stop"
	}
	last := 0
	for i := 1; i < len(st); i++ {
		if st[i].arr < 0 {
			continue
		}
		from, to := st[last].dep, st[i].arr
		for k := last + 1; k < i; k++ {
			v := from + (to-from)*int32(k-last)/int32(i-last)
			st[k].arr, st[k].dep = v, v
		}
		last = i
	}
	for i := range st {
		if st[i].dep < st[i].arr || (i > 0 && st[i].arr < st[i-1].dep) {
			return "times go backwards"
		}
	}
	return ""
}
