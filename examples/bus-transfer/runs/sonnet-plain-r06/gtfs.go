package main

import (
	"archive/zip"
	"bufio"
	"encoding/csv"
	"errors"
	"fmt"
	"io"
	"io/fs"
	"os"
	"slices"
	"strconv"
	"strings"
)

// table is one CSV file being read.
type table struct {
	name string
	r    *csv.Reader
	cols map[string]int
	rec  []string
}

func (t *table) get(col string) string {
	if i, ok := t.cols[col]; ok && i < len(t.rec) {
		return strings.TrimSpace(t.rec[i])
	}
	return ""
}

// readTable calls row for each data row. It returns fs.ErrNotExist if the file
// is absent.
func readTable(fsys fs.FS, name string, required []string, row func(*table) error) error {
	f, err := fsys.Open(name)
	if err != nil {
		return err
	}
	defer f.Close()
	br := bufio.NewReaderSize(f, 1<<20)
	if b, _ := br.Peek(3); string(b) == "\xef\xbb\xbf" {
		br.Discard(3)
	}
	t := &table{name: name, r: csv.NewReader(br), cols: map[string]int{}}
	t.r.FieldsPerRecord = -1
	t.r.ReuseRecord = true
	head, err := t.r.Read()
	if err != nil {
		return fmt.Errorf("%s: cannot read header: %w", name, err)
	}
	for i, h := range head {
		t.cols[strings.TrimSpace(h)] = i
	}
	for _, c := range required {
		if _, ok := t.cols[c]; !ok {
			return fmt.Errorf("%s: missing column %q", name, c)
		}
	}
	for {
		t.rec, err = t.r.Read()
		if err == io.EOF {
			return nil
		}
		if err != nil {
			return fmt.Errorf("%s: %w", name, err)
		}
		if err := row(t); err != nil {
			line, _ := t.r.FieldPos(0)
			return fmt.Errorf("%s line %d: %w", name, line, err)
		}
	}
}

// parseTime reads H:MM or H:MM:SS; hours may be 24 or more.
func parseTime(s string) (int32, error) {
	parts := strings.Split(s, ":")
	if len(parts) < 2 || len(parts) > 3 {
		return 0, fmt.Errorf("bad time %q", s)
	}
	var v [3]int
	for i, p := range parts {
		x, err := strconv.Atoi(p)
		if err != nil || x < 0 || (i > 0 && x > 59) || x > 240 {
			return 0, fmt.Errorf("bad time %q", s)
		}
		v[i] = x
	}
	return int32(v[0]*3600 + v[1]*60 + v[2]), nil
}

type stopTime struct {
	seq               int
	stop              int32
	arr, dep          int32 // -1 = not given
	canBoard, canExit bool
}

type tripInfo struct {
	id, headsign   string
	route, service int32
	times          []stopTime
	bad            string
}

// Load reads a GTFS feed from a directory or a .zip file. minChange is the
// shortest time, in seconds, allowed for changing buses.
func Load(path string, minChange int32) (*Network, error) {
	info, err := os.Stat(path)
	if err != nil {
		return nil, err
	}
	if info.IsDir() {
		return LoadFS(os.DirFS(path), minChange)
	}
	z, err := zip.OpenReader(path)
	if err != nil {
		return nil, fmt.Errorf("%s is neither a folder nor a zip file: %w", path, err)
	}
	defer z.Close()
	return LoadFS(z, minChange)
}

func LoadFS(fsys fs.FS, minChange int32) (*Network, error) {
	n := &Network{stopIndex: map[string]int32{}, minChange: minChange}
	warnings := map[string]int{} // message -> count
	examples := map[string]string{}
	var warnOrder []string
	warn := func(msg, example string) {
		if warnings[msg] == 0 {
			warnOrder = append(warnOrder, msg)
			examples[msg] = example
		}
		warnings[msg]++
	}
	need := func(name string, cols []string, row func(*table) error) error {
		err := readTable(fsys, name, cols, row)
		if errors.Is(err, fs.ErrNotExist) {
			return fmt.Errorf("required file %s not found", name)
		}
		return err
	}
	optional := func(name string, cols []string, row func(*table) error) (bool, error) {
		err := readTable(fsys, name, cols, row)
		if errors.Is(err, fs.ErrNotExist) {
			return false, nil
		}
		return true, err
	}

	err := need("stops.txt", []string{"stop_id"}, func(t *table) error {
		id := t.get("stop_id")
		if _, dup := n.stopIndex[id]; dup || id == "" {
			return fmt.Errorf("empty or duplicate stop_id %q", id)
		}
		s := Stop{ID: strings.Clone(id), Name: strings.Clone(t.get("stop_name")), Parent: strings.Clone(t.get("parent_station"))}
		lat, e1 := strconv.ParseFloat(t.get("stop_lat"), 64)
		lon, e2 := strconv.ParseFloat(t.get("stop_lon"), 64)
		if e1 == nil && e2 == nil {
			s.Lat, s.Lon, s.HasPos = lat, lon, true
		}
		if s.Name == "" {
			s.Name = s.ID
		}
		n.stopIndex[s.ID] = int32(len(n.Stops))
		n.Stops = append(n.Stops, s)
		return nil
	})
	if err != nil {
		return nil, err
	}

	routeIndex := map[string]int32{}
	err = need("routes.txt", []string{"route_id"}, func(t *table) error {
		name := t.get("route_short_name")
		if name == "" {
			name = t.get("route_long_name")
		}
		if name == "" {
			name = t.get("route_id")
		}
		routeIndex[strings.Clone(t.get("route_id"))] = int32(len(n.Routes))
		n.Routes = append(n.Routes, strings.Clone(name))
		return nil
	})
	if err != nil {
		return nil, err
	}

	// Calendars. Without either file every trip runs every day.
	serviceIndex := map[string]int32{}
	service := func(id string) *Service {
		i, ok := serviceIndex[id]
		if !ok {
			i = int32(len(n.Services))
			serviceIndex[strings.Clone(id)] = i
			n.Services = append(n.Services, Service{Added: map[int]bool{}, Removed: map[int]bool{}})
		}
		return &n.Services[i]
	}
	date := func(s string) (int, error) {
		v, err := strconv.Atoi(s)
		if err != nil || len(s) != 8 {
			return 0, fmt.Errorf("bad date %q (want YYYYMMDD)", s)
		}
		return v, nil
	}
	days := []string{"sunday", "monday", "tuesday", "wednesday", "thursday", "friday", "saturday"}
	hasCal, err := optional("calendar.txt", append([]string{"service_id", "start_date", "end_date"}, days...), func(t *table) (err error) {
		s := service(t.get("service_id"))
		for i, d := range days {
			s.Weekdays[i] = t.get(d) == "1"
		}
		if s.Start, err = date(t.get("start_date")); err != nil {
			return err
		}
		s.End, err = date(t.get("end_date"))
		return err
	})
	if err != nil {
		return nil, err
	}
	hasDates, err := optional("calendar_dates.txt", []string{"service_id", "date", "exception_type"}, func(t *table) error {
		s := service(t.get("service_id"))
		d, err := date(t.get("date"))
		if err != nil {
			return err
		}
		switch t.get("exception_type") {
		case "1":
			s.Added[d] = true
		case "2":
			s.Removed[d] = true
		default:
			return fmt.Errorf("bad exception_type %q", t.get("exception_type"))
		}
		return nil
	})
	if err != nil {
		return nil, err
	}
	everyDay := !hasCal && !hasDates
	if everyDay {
		n.Services = []Service{{Always: true}}
	}

	var trips []tripInfo
	unlisted := map[string]bool{} // service_ids that no calendar mentions
	tripIndex := map[string]int32{}
	err = need("trips.txt", []string{"trip_id", "route_id"}, func(t *table) error {
		id := strings.Clone(t.get("trip_id"))
		if _, dup := tripIndex[id]; dup || id == "" {
			return fmt.Errorf("empty or duplicate trip_id %q", id)
		}
		route, ok := routeIndex[t.get("route_id")]
		if !ok {
			return fmt.Errorf("unknown route_id %q", t.get("route_id"))
		}
		var svc int32
		if !everyDay {
			sid := t.get("service_id")
			if _, ok := serviceIndex[sid]; !ok {
				unlisted[strings.Clone(sid)] = true
				service(sid)
			}
			if unlisted[sid] {
				warn("trips whose service_id is in no calendar never run", id)
			}
			svc = serviceIndex[sid]
		}
		tripIndex[id] = int32(len(trips))
		trips = append(trips, tripInfo{id: id, headsign: strings.Clone(t.get("trip_headsign")), route: route, service: svc})
		return nil
	})
	if err != nil {
		return nil, err
	}

	err = need("stop_times.txt", []string{"trip_id", "stop_id", "stop_sequence", "arrival_time", "departure_time"}, func(t *table) error {
		ti, ok := tripIndex[t.get("trip_id")]
		if !ok {
			warn("stop times of unknown trips ignored", t.get("trip_id"))
			return nil
		}
		tr := &trips[ti]
		stop, ok := n.stopIndex[t.get("stop_id")]
		if !ok {
			tr.bad = "unknown stop " + t.get("stop_id")
			return nil
		}
		seq, err := strconv.Atoi(t.get("stop_sequence"))
		if err != nil {
			return fmt.Errorf("bad stop_sequence %q", t.get("stop_sequence"))
		}
		st := stopTime{seq: seq, stop: stop, arr: -1, dep: -1,
			canBoard: t.get("pickup_type") != "1", canExit: t.get("drop_off_type") != "1"}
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
		tr.times = append(tr.times, st)
		return nil
	})
	if err != nil {
		return nil, err
	}

	// Trips given as "every N minutes".
	type freq struct{ start, end, headway int32 }
	freqs := map[int32][]freq{}
	_, err = optional("frequencies.txt", []string{"trip_id", "start_time", "end_time", "headway_secs"}, func(t *table) error {
		ti, ok := tripIndex[t.get("trip_id")]
		if !ok {
			warn("frequencies of unknown trips ignored", t.get("trip_id"))
			return nil
		}
		start, e1 := parseTime(t.get("start_time"))
		end, e2 := parseTime(t.get("end_time"))
		h, e3 := strconv.Atoi(t.get("headway_secs"))
		if e1 != nil || e2 != nil || e3 != nil || h <= 0 {
			return errors.New("bad start_time, end_time or headway_secs")
		}
		if t.get("exact_times") != "1" {
			warn("frequency-based trips have approximate times; planned as if exact", trips[ti].id)
		}
		freqs[ti] = append(freqs[ti], freq{start, end, int32(h)})
		return nil
	})
	if err != nil {
		return nil, err
	}

	for ti := range trips {
		tr := &trips[ti]
		if tr.bad == "" {
			tr.bad = tr.prepare()
		}
		if tr.bad != "" {
			warn("unusable trips skipped", tr.id+": "+tr.bad)
			continue
		}
		k := len(tr.times)
		r := rawTrip{route: tr.route, stops: make([]int32, k), canBoard: make([]bool, k), canExit: make([]bool, k)}
		headsign := tr.headsign
		if headsign == "" {
			headsign = n.Stops[tr.times[k-1].stop].Name
		}
		arr, dep := make([]int32, k), make([]int32, k)
		for i, st := range tr.times {
			r.stops[i], r.canBoard[i], r.canExit[i] = st.stop, st.canBoard, st.canExit
			arr[i], dep[i] = st.arr, st.dep
		}
		r.trip = Trip{ID: tr.id, Headsign: headsign, Service: tr.service, Arr: arr, Dep: dep}
		if fl, ok := freqs[int32(ti)]; ok {
			base := dep[0]
			for _, f := range fl {
				for at := f.start; at < f.end; at += f.headway {
					c := r
					c.trip.Arr, c.trip.Dep = make([]int32, k), make([]int32, k)
					for i := range arr {
						// The first arrival may precede the first departure.
						c.trip.Arr[i], c.trip.Dep[i] = max(0, arr[i]-base+at), dep[i]-base+at
					}
					n.raw = append(n.raw, c)
				}
			}
		} else {
			n.raw = append(n.raw, r)
		}
		tr.times = nil
	}

	if err := n.loadTransfers(optional, warn); err != nil {
		return nil, err
	}
	n.finish()
	for _, m := range warnOrder {
		n.Warnings = append(n.Warnings, fmt.Sprintf("%s (%d, e.g. %s)", m, warnings[m], examples[m]))
	}
	return n, nil
}

// prepare orders a trip's stop times, fills gaps and checks them. It returns a
// reason if the trip cannot be used.
func (tr *tripInfo) prepare() string {
	ts := tr.times
	if len(ts) < 2 {
		return "fewer than two stops"
	}
	slices.SortStableFunc(ts, func(a, b stopTime) int { return a.seq - b.seq })
	for i := range ts {
		if i > 0 && ts[i].seq == ts[i-1].seq {
			return "repeated stop_sequence"
		}
		if ts[i].arr < 0 {
			ts[i].arr = ts[i].dep
		}
		if ts[i].dep < 0 {
			ts[i].dep = ts[i].arr
		}
	}
	if ts[0].arr < 0 || ts[len(ts)-1].arr < 0 {
		return "no time at first or last stop"
	}
	// Spread untimed stops evenly between the timed ones around them.
	last := 0
	for i := 1; i < len(ts); i++ {
		if ts[i].arr < 0 {
			continue
		}
		for j := last + 1; j < i; j++ {
			at := ts[last].dep + int32(int64(ts[i].arr-ts[last].dep)*int64(j-last)/int64(i-last))
			ts[j].arr, ts[j].dep = at, at
		}
		last = i
	}
	for i := range ts {
		if ts[i].dep < ts[i].arr || (i > 0 && ts[i].arr < ts[i-1].dep) {
			return "times go backwards (after midnight, write 24:05, not 00:05)"
		}
	}
	return ""
}

// loadTransfers sets up change times and walks: between platforms of one
// station, plus whatever transfers.txt says.
func (n *Network) loadTransfers(optional func(string, []string, func(*table) error) (bool, error), warn func(string, string)) error {
	n.change = filled(len(n.Stops), n.minChange)
	n.walks = make([][]Walk, len(n.Stops))
	children := map[string][]int32{}
	for i, s := range n.Stops {
		if s.Parent != "" {
			children[s.Parent] = append(children[s.Parent], int32(i))
		}
	}
	type pair struct{ a, b int32 }
	walk := map[pair]int32{}
	for _, c := range children {
		for _, a := range c {
			for _, b := range c {
				if a != b {
					walk[pair{a, b}] = 0
				}
			}
		}
	}
	expand := func(id string) []int32 {
		if c := children[id]; len(c) > 0 {
			return c
		}
		if i, ok := n.stopIndex[id]; ok {
			return []int32{i}
		}
		return nil
	}
	// Rules naming a station apply first, so rules naming a platform win.
	type rule struct {
		a, b           []int32
		kind           string
		seconds        int32
		specificity    int
		sameStationRow bool
	}
	var rules []rule
	_, err := optional("transfers.txt", []string{"from_stop_id", "to_stop_id"}, func(t *table) error {
		from, to := t.get("from_stop_id"), t.get("to_stop_id")
		kind := t.get("transfer_type")
		if t.get("from_route_id")+t.get("to_route_id")+t.get("from_trip_id")+t.get("to_trip_id") != "" || kind == "4" || kind == "5" {
			warn("route- or trip-specific transfer rules are not supported and were ignored", from+" to "+to)
			return nil
		}
		r := rule{a: expand(from), b: expand(to), kind: kind, sameStationRow: from == to}
		if r.a == nil || r.b == nil {
			warn("transfers between unknown stops ignored", from+" to "+to)
			return nil
		}
		if len(children[from]) == 0 {
			r.specificity++
		}
		if len(children[to]) == 0 {
			r.specificity++
		}
		if s := t.get("min_transfer_time"); s != "" {
			v, err := strconv.Atoi(s)
			if err != nil || v < 0 || v > daySeconds {
				return fmt.Errorf("bad min_transfer_time %q", s)
			}
			r.seconds = int32(v)
		}
		rules = append(rules, r)
		return nil
	})
	if err != nil {
		return err
	}
	slices.SortStableFunc(rules, func(x, y rule) int { return x.specificity - y.specificity })
	for _, r := range rules {
		for _, a := range r.a {
			for _, b := range r.b {
				switch {
				case a == b && r.kind == "3":
					n.change[a] = never
				case a == b:
					n.change[a] = max(n.minChange, r.seconds)
				case r.kind == "3":
					delete(walk, pair{a, b})
				default:
					walk[pair{a, b}] = r.seconds
				}
			}
		}
	}
	for p, s := range walk {
		n.walks[p.a] = append(n.walks[p.a], Walk{p.b, s})
	}
	for _, w := range n.walks {
		slices.SortFunc(w, func(x, y Walk) int { return int(x.To - y.To) })
	}
	return nil
}
