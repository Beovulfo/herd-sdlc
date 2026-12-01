package main

import (
	"archive/zip"
	"bufio"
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

type Service struct {
	Days       [7]bool // Sunday first, as time.Weekday
	Start, End string  // YYYYMMDD, inclusive
	Except     map[string]bool
}

func (s *Service) RunsOn(d time.Time) bool {
	k := d.Format("20060102")
	if v, ok := s.Except[k]; ok {
		return v
	}
	return s.Days[d.Weekday()] && k >= s.Start && k <= s.End
}

type Options struct {
	Change     int32   // minimum seconds to change buses
	WalkRadius float64 // metres; 0 = only walks listed in the data
	WalkSpeed  float64 // metres per second
}

// table calls fn for each row of a CSV file; get returns "" for absent columns.
func table(fsys fs.FS, name string, required bool, need []string, fn func(get func(string) string) error) error {
	f, err := fsys.Open(name)
	if errors.Is(err, fs.ErrNotExist) && !required {
		return nil
	}
	if err != nil {
		return fmt.Errorf("cannot read %s: %w", name, err)
	}
	defer f.Close()
	br := bufio.NewReaderSize(f, 1<<20)
	if b, _ := br.Peek(3); string(b) == "\xef\xbb\xbf" {
		br.Discard(3)
	}
	r := csv.NewReader(br)
	r.FieldsPerRecord = -1
	r.ReuseRecord = true
	r.TrimLeadingSpace = true
	head, err := r.Read()
	if err != nil {
		return fmt.Errorf("%s: no header: %w", name, err)
	}
	cols := map[string]int{}
	for i, h := range head {
		cols[strings.TrimSpace(h)] = i
	}
	for _, c := range need {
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
		if err != nil {
			return fmt.Errorf("%s: %w", name, err) // csv errors carry the line
		}
		if err = fn(get); err != nil {
			line, _ := r.FieldPos(0)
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
		for i := range p {
			n, err := strconv.Atoi(p[i])
			ok = ok && err == nil && n >= 0 && (i == 0 && n < 240 || i > 0 && n < 60)
			v[i] = n
		}
		if ok {
			return int32(v[0]*3600 + v[1]*60 + v[2]), nil
		}
	}
	return 0, fmt.Errorf("bad time %q", s)
}

// Load reads a GTFS feed from a directory or a .zip file.
func Load(path string, opt Options) (*Network, error) {
	info, err := os.Stat(path)
	if err != nil {
		return nil, err
	}
	if info.IsDir() {
		return load(os.DirFS(path), opt)
	}
	z, err := zip.OpenReader(path)
	if err != nil {
		return nil, fmt.Errorf("%s: %w", path, err)
	}
	defer z.Close()
	return load(z, opt)
}

type rawTime struct {
	StopTime
	seq           int
	hasArr, hasDp bool
}

func load(fsys fs.FS, opt Options) (*Network, error) {
	n := &Network{}
	warn := func(f string, a ...any) { n.Warnings = append(n.Warnings, fmt.Sprintf(f, a...)) }

	stopIdx := map[string]int32{}
	err := table(fsys, "stops.txt", true, []string{"stop_id"}, func(get func(string) string) error {
		s := Stop{ID: strings.Clone(get("stop_id")), Name: strings.Clone(get("stop_name")), Parent: strings.Clone(get("parent_station"))}
		if _, dup := stopIdx[s.ID]; dup || s.ID == "" {
			return fmt.Errorf("empty or duplicate stop_id %q", s.ID)
		}
		lat, e1 := strconv.ParseFloat(get("stop_lat"), 64)
		lon, e2 := strconv.ParseFloat(get("stop_lon"), 64)
		s.Lat, s.Lon, s.HasPos = lat, lon, e1 == nil && e2 == nil
		stopIdx[s.ID] = int32(len(n.Stops))
		n.Stops = append(n.Stops, s)
		return nil
	})
	if err != nil {
		return nil, err
	}

	routeIdx := map[string]int32{}
	err = table(fsys, "routes.txt", true, []string{"route_id"}, func(get func(string) string) error {
		id := strings.Clone(get("route_id"))
		name := get("route_short_name")
		if name == "" {
			name = get("route_long_name")
		}
		if name == "" {
			name = id
		}
		routeIdx[id] = int32(len(n.Routes))
		n.Routes = append(n.Routes, Route{id, strings.Clone(name)})
		return nil
	})
	if err != nil {
		return nil, err
	}

	svcIdx := map[string]int32{}
	service := func(id string) int32 {
		i, ok := svcIdx[id]
		if !ok {
			i = int32(len(n.Services))
			svcIdx[strings.Clone(id)] = i
			n.Services = append(n.Services, Service{Except: map[string]bool{}})
		}
		return i
	}
	err = table(fsys, "calendar.txt", false, []string{"service_id", "start_date", "end_date"}, func(get func(string) string) error {
		s := &n.Services[service(get("service_id"))]
		for i, d := range []string{"sunday", "monday", "tuesday", "wednesday", "thursday", "friday", "saturday"} {
			s.Days[i] = get(d) == "1"
		}
		s.Start, s.End = strings.Clone(get("start_date")), strings.Clone(get("end_date"))
		return nil
	})
	if err != nil {
		return nil, err
	}
	err = table(fsys, "calendar_dates.txt", false, []string{"service_id", "date", "exception_type"}, func(get func(string) string) error {
		n.Services[service(get("service_id"))].Except[strings.Clone(get("date"))] = get("exception_type") == "1"
		return nil
	})
	if err != nil {
		return nil, err
	}
	if len(n.Services) == 0 {
		return nil, errors.New("no service days: need calendar.txt or calendar_dates.txt")
	}

	tripIdx := map[string]int32{}
	var trips []*Trip
	unknownSvc := 0
	err = table(fsys, "trips.txt", true, []string{"trip_id", "route_id", "service_id"}, func(get func(string) string) error {
		id := strings.Clone(get("trip_id"))
		r, ok := routeIdx[get("route_id")]
		if !ok {
			return fmt.Errorf("unknown route_id %q", get("route_id"))
		}
		if _, dup := tripIdx[id]; dup {
			return fmt.Errorf("duplicate trip_id %q", id)
		}
		if _, ok := svcIdx[get("service_id")]; !ok {
			unknownSvc++
		}
		tripIdx[id] = int32(len(trips))
		trips = append(trips, &Trip{ID: id, Route: r, Service: service(get("service_id")), Headsign: strings.Clone(get("trip_headsign"))})
		return nil
	})
	if err != nil {
		return nil, err
	}
	if unknownSvc > 0 {
		warn("%d trips have a service_id with no calendar entry and never run", unknownSvc)
	}

	times := make([][]rawTime, len(trips))
	err = table(fsys, "stop_times.txt", true, []string{"trip_id", "stop_id", "stop_sequence", "arrival_time", "departure_time"}, func(get func(string) string) error {
		t, ok := tripIdx[get("trip_id")]
		if !ok {
			return fmt.Errorf("unknown trip_id %q", get("trip_id"))
		}
		s, ok := stopIdx[get("stop_id")]
		if !ok {
			return fmt.Errorf("unknown stop_id %q", get("stop_id"))
		}
		seq, err := strconv.Atoi(get("stop_sequence"))
		if err != nil {
			return fmt.Errorf("bad stop_sequence %q", get("stop_sequence"))
		}
		rt := rawTime{seq: seq, StopTime: StopTime{Stop: s, NoBoard: get("pickup_type") == "1", NoOff: get("drop_off_type") == "1"}}
		if v := get("arrival_time"); v != "" {
			if rt.Arr, err = parseTime(v); err != nil {
				return err
			}
			rt.hasArr = true
		}
		if v := get("departure_time"); v != "" {
			if rt.Dep, err = parseTime(v); err != nil {
				return err
			}
			rt.hasDp = true
		}
		times[t] = append(times[t], rt)
		return nil
	})
	if err != nil {
		return nil, err
	}

	var bad []string
	estimated := 0
	for i, t := range trips {
		var ok bool
		var est int
		t.Times, est, ok = finishTimes(times[i])
		estimated += est
		if !ok {
			bad = append(bad, t.ID)
		}
		times[i] = nil
	}
	if len(bad) > 0 {
		warn("%d trips ignored (fewer than 2 stops, times going backwards, or no time at an end), e.g. %q", len(bad), bad[0])
	}
	if estimated > 0 {
		warn("%d stop times were blank and have been estimated by even spacing", estimated)
	}

	// frequencies.txt: replace the template trip by one trip per departure.
	freq := map[int32][]*Trip{}
	approx := false
	err = table(fsys, "frequencies.txt", false, []string{"trip_id", "start_time", "end_time", "headway_secs"}, func(get func(string) string) error {
		i, ok := tripIdx[get("trip_id")]
		if !ok {
			return fmt.Errorf("unknown trip_id %q", get("trip_id"))
		}
		a, e1 := parseTime(get("start_time"))
		b, e2 := parseTime(get("end_time"))
		h, e3 := strconv.Atoi(get("headway_secs"))
		if e1 != nil || e2 != nil || e3 != nil || h <= 0 {
			return errors.New("bad frequency entry")
		}
		approx = approx || get("exact_times") != "1"
		base := trips[i]
		if _, ok := freq[i]; !ok {
			freq[i] = []*Trip{}
		}
		if base.Times == nil {
			return nil
		}
		for at := a; at < b; at += int32(h) {
			c := *base
			c.Times = slices.Clone(base.Times)
			shift := at - base.Times[0].Dep
			for k := range c.Times {
				c.Times[k].Arr += shift
				c.Times[k].Dep += shift
			}
			freq[i] = append(freq[i], &c)
		}
		return nil
	})
	if err != nil {
		return nil, err
	}
	if approx {
		warn("some routes are given as \"every N minutes\"; their times are treated as exact but are approximate")
	}
	var all []*Trip
	for i, t := range trips {
		if f, ok := freq[int32(i)]; ok {
			all = append(all, f...)
		} else if t.Times != nil {
			all = append(all, t)
		}
	}
	if len(all) == 0 {
		return nil, errors.New("the feed contains no usable trips")
	}
	n.buildPatterns(all)
	if err := n.buildWalks(fsys, stopIdx, opt, warn); err != nil {
		return nil, err
	}
	return n, nil
}

// finishTimes orders a trip's calls, fills blank times and validates them.
func finishTimes(raw []rawTime) (out []StopTime, estimated int, ok bool) {
	if len(raw) < 2 {
		return nil, 0, false
	}
	slices.SortStableFunc(raw, func(a, b rawTime) int { return a.seq - b.seq })
	for i := range raw {
		r := &raw[i]
		if !r.hasArr && r.hasDp {
			r.Arr, r.hasArr = r.Dep, true
		}
		if !r.hasDp && r.hasArr {
			r.Dep, r.hasDp = r.Arr, true
		}
	}
	if !raw[0].hasArr || !raw[len(raw)-1].hasArr {
		return nil, 0, false
	}
	last := 0
	for i := 1; i < len(raw); i++ {
		if !raw[i].hasArr {
			continue
		}
		for j := last + 1; j < i; j++ {
			v := raw[last].Dep + (raw[i].Arr-raw[last].Dep)*int32(j-last)/int32(i-last)
			raw[j].Arr, raw[j].Dep = v, v
			estimated++
		}
		last = i
	}
	out = make([]StopTime, len(raw))
	prev := int32(0)
	for i, r := range raw {
		if r.Arr < prev || r.Dep < r.Arr {
			return nil, 0, false
		}
		prev = r.Dep
		out[i] = r.StopTime
	}
	return out, estimated, true
}

// buildWalks sets change times and footpaths from transfers.txt, stations and,
// optionally, distance.
func (n *Network) buildWalks(fsys fs.FS, stopIdx map[string]int32, opt Options, warn func(string, ...any)) error {
	children := map[int32][]int32{}
	for i, s := range n.Stops {
		if p, ok := stopIdx[s.Parent]; ok {
			children[p] = append(children[p], int32(i))
		}
	}
	expand := func(s int32) []int32 {
		if c := children[s]; len(c) > 0 {
			return c
		}
		return []int32{s}
	}

	type pair struct{ a, b int32 }
	links := map[pair]int32{} // seconds; -1 = forbidden
	// Nearby stops first, then station platforms, then the explicit data wins.
	if opt.WalkRadius > 0 {
		size := opt.WalkRadius / 111000 // degrees of latitude
		type cell struct{ x, y int }
		grid := map[cell][]int32{}
		key := func(s Stop) cell {
			return cell{int(math.Floor(s.Lon / size)), int(math.Floor(s.Lat / size))}
		}
		for i, s := range n.Stops {
			if s.HasPos && len(n.visits[i]) > 0 {
				grid[key(s)] = append(grid[key(s)], int32(i))
			}
		}
		for c, in := range grid {
			for _, a := range in {
				// A degree of longitude shrinks away from the equator.
				reach := int(math.Ceil(1.01 / max(math.Cos(n.Stops[a].Lat*math.Pi/180), 0.01)))
				for dx := -reach; dx <= reach; dx++ {
					for dy := -1; dy <= 1; dy++ {
						for _, b := range grid[cell{c.x + dx, c.y + dy}] {
							if d := metres(n.Stops[a], n.Stops[b]); a != b && d <= opt.WalkRadius {
								links[pair{a, b}] = int32(math.Ceil(d / opt.WalkSpeed))
							}
						}
					}
				}
			}
		}
	}
	for _, c := range children {
		for _, a := range c {
			for _, b := range c {
				if a != b {
					links[pair{a, b}] = opt.Change
				}
			}
		}
	}

	n.change = make([]int32, len(n.Stops))
	for i := range n.change {
		n.change[i] = opt.Change
	}
	specific := 0
	err := table(fsys, "transfers.txt", false, []string{"from_stop_id", "to_stop_id"}, func(get func(string) string) error {
		if get("from_route_id")+get("to_route_id")+get("from_trip_id")+get("to_trip_id") != "" {
			specific++
			return nil
		}
		a, ok1 := stopIdx[get("from_stop_id")]
		b, ok2 := stopIdx[get("to_stop_id")]
		if !ok1 || !ok2 {
			return errors.New("unknown stop_id")
		}
		secs := int32(0)
		if v := get("min_transfer_time"); v != "" {
			x, err := strconv.Atoi(v)
			if err != nil || x < 0 {
				return fmt.Errorf("bad min_transfer_time %q", v)
			}
			secs = int32(x)
		}
		switch get("transfer_type") {
		case "3":
			secs = -1
		case "4", "5":
			specific++
			return nil
		}
		for _, x := range expand(a) {
			for _, y := range expand(b) {
				switch {
				case x != y:
					links[pair{x, y}] = secs
				case secs < 0:
					n.change[x] = -1
				default:
					n.change[x] = max(secs, opt.Change)
				}
			}
		}
		return nil
	})
	if err != nil {
		return err
	}
	if specific > 0 {
		warn("%d route- or trip-specific rules in transfers.txt are not supported and were ignored", specific)
	}
	// Between two buses a walk is padded to the minimum change time (see Search);
	// at the start or end of a journey it takes its real time.
	n.minWalk = opt.Change
	n.walks = make([][]walk, len(n.Stops))
	for p, secs := range links {
		if secs >= 0 {
			n.walks[p.a] = append(n.walks[p.a], walk{p.b, secs})
		}
	}
	for _, w := range n.walks {
		slices.SortFunc(w, func(a, b walk) int { return int(a.to - b.to) })
	}
	return nil
}
