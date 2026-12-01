package main

import (
	"archive/zip"
	"encoding/csv"
	"errors"
	"fmt"
	"io"
	"io/fs"
	"math"
	"os"
	"slices"
	"strconv"
	"strings"
	"time"
)

const daySec = 86400

type Stop struct {
	ID, Name, Parent string
	Lat, Lon         float64
	HasPos           bool
}

// StopTime is one call of a trip. Times are seconds from the service day's
// midnight and may exceed 24h.
type StopTime struct {
	Stop, Arr, Dep    int32
	NoBoard, NoAlight bool
}

type Trip struct {
	ID, Route, Headsign string
	Service             int32
	Calls               []StopTime
}

type Service struct {
	weekdays   [7]bool // indexed by time.Weekday
	start, end string  // YYYYMMDD; empty if no calendar.txt row
	exceptions map[string]bool
}

type departure struct{ Time, Trip, Index int32 }

type footpath struct{ To, Secs int32 }

type Network struct {
	Stops    []Stop
	Trips    []Trip
	Services []Service
	Warnings []string

	stopIdx   map[string]int32
	children  map[string][]int32
	deps      [][]departure // per stop, sorted by time
	walks     [][]footpath  // changes to *other* stops
	selfSecs  []int32       // change time at the same stop; -1 = forbidden
	calendars bool          // false: every trip runs every day
	maxTime   int32
}

// table streams a CSV file, calling fn once per row with a column getter.
func table(fsys fs.FS, name string, required bool, cols []string, fn func(get func(string) string) error) error {
	f, err := fsys.Open(name)
	if errors.Is(err, fs.ErrNotExist) && !required {
		return nil
	}
	if err != nil {
		return fmt.Errorf("%s: %w", name, err)
	}
	defer f.Close()
	r := csv.NewReader(f)
	r.FieldsPerRecord = -1
	r.LazyQuotes = true
	r.ReuseRecord = true
	head, err := r.Read()
	if err != nil {
		return fmt.Errorf("%s: reading header: %w", name, err)
	}
	col := map[string]int{}
	for i, h := range head {
		col[strings.TrimSpace(strings.TrimPrefix(h, "\ufeff"))] = i
	}
	for _, c := range cols {
		if _, ok := col[c]; !ok {
			return fmt.Errorf("%s: missing column %q", name, c)
		}
	}
	var rec []string
	get := func(c string) string {
		if i, ok := col[c]; ok && i < len(rec) {
			return strings.TrimSpace(rec[i])
		}
		return ""
	}
	for {
		rec, err = r.Read()
		if err == io.EOF {
			return nil
		}
		if err != nil {
			return fmt.Errorf("%s: %w", name, err)
		}
		line, _ := r.FieldPos(0)
		if err := fn(get); err != nil {
			return fmt.Errorf("%s line %d: %w", name, line, err)
		}
	}
}

// parseTime reads H:MM or H:MM:SS; hours may exceed 23.
func parseTime(s string) (int32, error) {
	p := strings.Split(s, ":")
	if len(p) == 2 || len(p) == 3 {
		var v [3]int
		ok := true
		for i, x := range p {
			n, err := strconv.Atoi(x)
			if err != nil || n < 0 || (i > 0 && n > 59) || n > 240 {
				ok = false
			}
			v[i] = n
		}
		if ok {
			return int32(v[0]*3600 + v[1]*60 + v[2]), nil
		}
	}
	return 0, fmt.Errorf("bad time %q", s)
}

// Load reads a GTFS feed from a directory or a .zip file.
func Load(path string) (*Network, error) {
	info, err := os.Stat(path)
	if err != nil {
		return nil, err
	}
	if info.IsDir() {
		return LoadFS(os.DirFS(path))
	}
	z, err := zip.OpenReader(path)
	if err != nil {
		return nil, fmt.Errorf("%s: %w", path, err)
	}
	defer z.Close()
	return LoadFS(z)
}

type rawCall struct {
	seq            int
	st             StopTime
	hasArr, hasDep bool
}

func LoadFS(fsys fs.FS) (*Network, error) {
	n := &Network{stopIdx: map[string]int32{}, children: map[string][]int32{}}

	err := table(fsys, "stops.txt", true, []string{"stop_id"}, func(get func(string) string) error {
		s := Stop{ID: get("stop_id"), Name: get("stop_name"), Parent: get("parent_station")}
		if _, dup := n.stopIdx[s.ID]; dup || s.ID == "" {
			return fmt.Errorf("empty or duplicate stop_id %q", s.ID)
		}
		lat, e1 := strconv.ParseFloat(get("stop_lat"), 64)
		lon, e2 := strconv.ParseFloat(get("stop_lon"), 64)
		if e1 == nil && e2 == nil {
			s.Lat, s.Lon, s.HasPos = lat, lon, true
		}
		i := int32(len(n.Stops))
		n.stopIdx[s.ID] = i
		// Only boardable stops/platforms belong to a station's group.
		if t := get("location_type"); s.Parent != "" && (t == "" || t == "0") {
			n.children[s.Parent] = append(n.children[s.Parent], i)
		}
		n.Stops = append(n.Stops, s)
		return nil
	})
	if err != nil {
		return nil, err
	}

	routes := map[string]string{}
	err = table(fsys, "routes.txt", true, []string{"route_id"}, func(get func(string) string) error {
		name := get("route_short_name")
		if name == "" {
			name = get("route_long_name")
		}
		if name == "" {
			name = get("route_id")
		}
		routes[get("route_id")] = name
		return nil
	})
	if err != nil {
		return nil, err
	}

	services := map[string]int32{}
	service := func(id string) *Service {
		i, ok := services[id]
		if !ok {
			i = int32(len(n.Services))
			services[id] = i
			n.Services = append(n.Services, Service{exceptions: map[string]bool{}})
		}
		return &n.Services[i]
	}
	err = table(fsys, "calendar.txt", false, []string{"service_id", "start_date", "end_date"}, func(get func(string) string) error {
		n.calendars = true
		s := service(get("service_id"))
		for d, name := range []string{"sunday", "monday", "tuesday", "wednesday", "thursday", "friday", "saturday"} {
			s.weekdays[d] = get(name) == "1"
		}
		s.start, s.end = get("start_date"), get("end_date")
		return nil
	})
	if err != nil {
		return nil, err
	}
	err = table(fsys, "calendar_dates.txt", false, []string{"service_id", "date", "exception_type"}, func(get func(string) string) error {
		n.calendars = true
		service(get("service_id")).exceptions[get("date")] = get("exception_type") == "1"
		return nil
	})
	if err != nil {
		return nil, err
	}

	tripIdx := map[string]int32{}
	err = table(fsys, "trips.txt", true, []string{"route_id", "trip_id"}, func(get func(string) string) error {
		id := get("trip_id")
		if _, dup := tripIdx[id]; dup {
			return fmt.Errorf("duplicate trip_id %q", id)
		}
		route, ok := routes[get("route_id")]
		if !ok {
			return fmt.Errorf("unknown route_id %q", get("route_id"))
		}
		service(get("service_id")) // a service with no calendar entry never runs
		tripIdx[id] = int32(len(n.Trips))
		n.Trips = append(n.Trips, Trip{ID: id, Route: route, Headsign: get("trip_headsign"), Service: services[get("service_id")]})
		return nil
	})
	if err != nil {
		return nil, err
	}

	calls := make([][]rawCall, len(n.Trips))
	err = table(fsys, "stop_times.txt", true, []string{"trip_id", "stop_id", "stop_sequence", "arrival_time", "departure_time"}, func(get func(string) string) error {
		t, ok := tripIdx[get("trip_id")]
		if !ok {
			return fmt.Errorf("unknown trip_id %q", get("trip_id"))
		}
		s, ok := n.stopIdx[get("stop_id")]
		if !ok {
			return fmt.Errorf("unknown stop_id %q", get("stop_id"))
		}
		seq, err := strconv.Atoi(get("stop_sequence"))
		if err != nil {
			return fmt.Errorf("bad stop_sequence %q", get("stop_sequence"))
		}
		c := rawCall{seq: seq, st: StopTime{Stop: s, NoBoard: get("pickup_type") == "1", NoAlight: get("drop_off_type") == "1"}}
		if v := get("arrival_time"); v != "" {
			if c.st.Arr, err = parseTime(v); err != nil {
				return err
			}
			c.hasArr = true
		}
		if v := get("departure_time"); v != "" {
			if c.st.Dep, err = parseTime(v); err != nil {
				return err
			}
			c.hasDep = true
		}
		calls[t] = append(calls[t], c)
		return nil
	})
	if err != nil {
		return nil, err
	}
	for t := range n.Trips {
		if n.Trips[t].Calls, err = finishCalls(calls[t]); err != nil {
			return nil, fmt.Errorf("stop_times.txt, trip %q: %w", n.Trips[t].ID, err)
		}
		calls[t] = nil
	}

	if err := n.expandFrequencies(fsys, tripIdx); err != nil {
		return nil, err
	}
	if err := n.loadTransfers(fsys); err != nil {
		return nil, err
	}
	n.index()
	return n, nil
}

// finishCalls orders a trip's calls, fills in blank (untimed) calls by even
// interpolation, and rejects timetables that go back in time.
func finishCalls(raw []rawCall) ([]StopTime, error) {
	slices.SortFunc(raw, func(a, b rawCall) int { return a.seq - b.seq })
	for i := range raw {
		c := &raw[i]
		if c.hasArr && !c.hasDep {
			c.st.Dep, c.hasDep = c.st.Arr, true
		}
		if c.hasDep && !c.hasArr {
			c.st.Arr, c.hasArr = c.st.Dep, true
		}
	}
	if len(raw) > 0 && (!raw[0].hasArr || !raw[len(raw)-1].hasArr) {
		return nil, errors.New("first and last stops need times")
	}
	out := make([]StopTime, len(raw))
	last := 0
	for i, c := range raw {
		out[i] = c.st
		if !c.hasArr {
			continue
		}
		prev := out[last].Dep
		if c.st.Dep < c.st.Arr || (i > 0 && c.st.Arr < prev) {
			return nil, fmt.Errorf("time goes backwards at stop_sequence %d (times after midnight must be written 24:00 and up)", c.seq)
		}
		for j := last + 1; j < i; j++ {
			t := prev + int32(int64(c.st.Arr-prev)*int64(j-last)/int64(i-last))
			out[j].Arr, out[j].Dep = t, t
		}
		last = i
	}
	return out, nil
}

// expandFrequencies replaces each headway-based trip with concrete departures.
func (n *Network) expandFrequencies(fsys fs.FS, tripIdx map[string]int32) error {
	replaced := map[int32]bool{}
	approx := false
	err := table(fsys, "frequencies.txt", false, []string{"trip_id", "start_time", "end_time", "headway_secs"}, func(get func(string) string) error {
		t, ok := tripIdx[get("trip_id")]
		if !ok {
			return fmt.Errorf("unknown trip_id %q", get("trip_id"))
		}
		start, e1 := parseTime(get("start_time"))
		end, e2 := parseTime(get("end_time"))
		head, e3 := strconv.Atoi(get("headway_secs"))
		if e1 != nil || e2 != nil || e3 != nil || head <= 0 {
			return errors.New("bad frequency row")
		}
		base := n.Trips[t]
		if len(base.Calls) == 0 {
			return nil
		}
		replaced[t] = true
		approx = approx || get("exact_times") != "1"
		for at := int(start); at < int(end); at += head {
			shift := int32(at) - base.Calls[0].Dep
			c := slices.Clone(base.Calls)
			for i := range c {
				c[i].Arr += shift
				c[i].Dep += shift
			}
			if c[0].Arr < 0 {
				c[0].Arr = 0
			}
			nt := base
			nt.Calls = c
			n.Trips = append(n.Trips, nt)
		}
		return nil
	})
	for t := range replaced {
		n.Trips[t].Calls = nil // the template itself does not run
	}
	if approx {
		n.Warnings = append(n.Warnings, "some services are headway-based (frequencies.txt, exact_times=0): their times are estimates")
	}
	return err
}

func (n *Network) loadTransfers(fsys fs.FS) error {
	n.walks = make([][]footpath, len(n.Stops))
	n.selfSecs = make([]int32, len(n.Stops))
	pairs := map[[2]int32]int32{} // -1 = forbidden

	// Platforms of one station are connected unless transfers.txt says otherwise.
	for _, kids := range n.children {
		for _, a := range kids {
			for _, b := range kids {
				if a != b {
					pairs[[2]int32{a, b}] = 0
				}
			}
		}
	}

	skipped := 0
	expand := func(id string) []int32 {
		if k := n.children[id]; len(k) > 0 {
			return k
		}
		if i, ok := n.stopIdx[id]; ok {
			return []int32{i}
		}
		return nil
	}
	err := table(fsys, "transfers.txt", false, []string{"from_stop_id", "to_stop_id"}, func(get func(string) string) error {
		typ := get("transfer_type")
		if get("from_trip_id")+get("to_trip_id")+get("from_route_id")+get("to_route_id") != "" || typ == "4" || typ == "5" {
			skipped++
			return nil
		}
		secs := 0
		if v := get("min_transfer_time"); v != "" {
			x, err := strconv.Atoi(v)
			if err != nil || x < 0 || x > daySec {
				return fmt.Errorf("bad min_transfer_time %q", v)
			}
			secs = x
		}
		if typ == "3" {
			secs = -1
		}
		for _, a := range expand(get("from_stop_id")) {
			for _, b := range expand(get("to_stop_id")) {
				pairs[[2]int32{a, b}] = int32(secs)
			}
		}
		return nil
	})
	for p, secs := range pairs {
		switch {
		case p[0] == p[1]:
			n.selfSecs[p[0]] = secs
		case secs >= 0:
			n.walks[p[0]] = append(n.walks[p[0]], footpath{p[1], secs})
		}
	}
	for _, w := range n.walks {
		slices.SortFunc(w, func(a, b footpath) int { return int(a.To - b.To) })
	}
	if skipped > 0 {
		n.Warnings = append(n.Warnings, fmt.Sprintf("ignored %d trip/route-specific or in-seat rules in transfers.txt", skipped))
	}
	return err
}

func (n *Network) index() {
	n.deps = make([][]departure, len(n.Stops))
	for t, trip := range n.Trips {
		for i, c := range trip.Calls {
			n.maxTime = max(n.maxTime, c.Arr, c.Dep)
			if i < len(trip.Calls)-1 && !c.NoBoard {
				n.deps[c.Stop] = append(n.deps[c.Stop], departure{c.Dep, int32(t), int32(i)})
			}
		}
	}
	for _, d := range n.deps {
		slices.SortFunc(d, func(a, b departure) int {
			if a.Time != b.Time {
				return int(a.Time - b.Time)
			}
			if a.Trip != b.Trip {
				return int(a.Trip - b.Trip)
			}
			return int(a.Index - b.Index)
		})
	}
}

func (n *Network) runs(service int32, date time.Time) bool {
	if !n.calendars {
		return true
	}
	s := &n.Services[service]
	d := date.Format("20060102")
	if v, ok := s.exceptions[d]; ok {
		return v
	}
	return s.start != "" && d >= s.start && d <= s.end && s.weekdays[date.Weekday()]
}

// FindStops resolves a stop ID, station ID or stop name to boardable stops.
func (n *Network) FindStops(q string) ([]int32, error) {
	if i, ok := n.stopIdx[q]; ok {
		if k := n.children[q]; len(k) > 0 {
			return append([]int32{i}, k...), nil
		}
		return []int32{i}, nil
	}
	var exact, partial []int32
	lq := strings.ToLower(strings.TrimSpace(q))
	for i, s := range n.Stops {
		name := strings.ToLower(s.Name)
		if name == lq {
			exact = append(exact, int32(i))
		} else if lq != "" && strings.Contains(name, lq) {
			partial = append(partial, int32(i))
		}
	}
	list := func(ids []int32) string {
		var b strings.Builder
		for k, i := range ids {
			if k == 10 {
				fmt.Fprintf(&b, "\n  ... and %d more", len(ids)-k)
				break
			}
			fmt.Fprintf(&b, "\n  %s  (id %s)", n.Stops[i].Name, n.Stops[i].ID)
		}
		return b.String()
	}
	switch {
	case len(exact) > 0 && n.samePlace(exact):
		out := slices.Clone(exact)
		for _, i := range exact {
			out = append(out, n.children[n.Stops[i].ID]...)
		}
		return out, nil
	case len(exact) > 0:
		return nil, fmt.Errorf("several different stops are called %q; use a stop id:%s", q, list(exact))
	case len(partial) > 0:
		return nil, fmt.Errorf("no stop is called %q; did you mean:%s", q, list(partial))
	}
	return nil, fmt.Errorf("unknown stop %q", q)
}

// samePlace reports whether same-named stops are one place (e.g. both sides of
// a street): one shared station, or all within 150 m of the first.
func (n *Network) samePlace(ids []int32) bool {
	if len(ids) == 1 {
		return true
	}
	root := func(i int32) string {
		if p := n.Stops[i].Parent; p != "" {
			return p
		}
		return n.Stops[i].ID
	}
	shared := true
	for _, i := range ids {
		shared = shared && root(i) == root(ids[0])
	}
	if shared {
		return true
	}
	a := n.Stops[ids[0]]
	for _, i := range ids {
		b := n.Stops[i]
		dy := (a.Lat - b.Lat) * 111_000
		dx := (a.Lon - b.Lon) * 111_000 * math.Cos(a.Lat*math.Pi/180)
		if !a.HasPos || !b.HasPos || math.Hypot(dx, dy) > 150 {
			return false
		}
	}
	return true
}
