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

// Options control how a timetable is loaded.
type Options struct {
	MinChange  time.Duration // shortest time allowed to change buses
	WalkRadius float64       // metres; 0 disables walks guessed from coordinates
	WalkSpeed  float64       // metres per second, for guessed walks
}

// Load reads a GTFS feed from a directory or a .zip file.
func Load(path string, opt Options) (*Network, error) {
	info, err := os.Stat(path)
	if err != nil {
		return nil, err
	}
	if info.IsDir() {
		return LoadFS(os.DirFS(path), opt)
	}
	z, err := zip.OpenReader(path)
	if err != nil {
		return nil, fmt.Errorf("%s: not a directory or zip file: %w", path, err)
	}
	defer z.Close()
	return LoadFS(z, opt)
}

type row struct {
	file   string
	line   int
	cols   map[string]int
	fields []string
}

func (r *row) get(name string) string {
	i, ok := r.cols[name]
	if !ok || i >= len(r.fields) {
		return ""
	}
	return strings.TrimSpace(r.fields[i])
}

func (r *row) errorf(format string, a ...any) error {
	return fmt.Errorf("%s line %d: %s", r.file, r.line, fmt.Sprintf(format, a...))
}

// readTable calls fn for each data row. A missing optional file is not an error.
func readTable(fsys fs.FS, name string, required bool, columns []string, fn func(*row) error) error {
	f, err := fsys.Open(name)
	if errors.Is(err, fs.ErrNotExist) && !required {
		return nil
	}
	if err != nil {
		return fmt.Errorf("cannot read %s: %w", name, err)
	}
	defer f.Close()
	c := csv.NewReader(f)
	c.FieldsPerRecord = -1
	c.ReuseRecord = true
	c.TrimLeadingSpace = true
	header, err := c.Read()
	if err != nil {
		return fmt.Errorf("%s: cannot read header: %w", name, err)
	}
	r := &row{file: name, line: 1, cols: map[string]int{}}
	for i, h := range header {
		r.cols[strings.TrimSpace(strings.TrimPrefix(h, "\ufeff"))] = i
	}
	for _, want := range columns {
		if _, ok := r.cols[want]; !ok {
			return fmt.Errorf("%s: missing column %q", name, want)
		}
	}
	for {
		rec, err := c.Read()
		if err == io.EOF {
			return nil
		}
		if err != nil {
			return fmt.Errorf("%s: %w", name, err)
		}
		r.line, _ = c.FieldPos(0)
		r.fields = rec
		if err := fn(r); err != nil {
			return err
		}
	}
}

// parseTime reads H:MM or H:MM:SS; hours may be 24 or more.
func parseTime(s string) (int32, error) {
	parts := strings.Split(s, ":")
	if len(parts) < 2 || len(parts) > 3 {
		return 0, fmt.Errorf("bad time %q", s)
	}
	total := 0
	for i, p := range parts {
		v, err := strconv.Atoi(p)
		if err != nil || v < 0 || (i > 0 && v > 59) || v > 240 {
			return 0, fmt.Errorf("bad time %q", s)
		}
		total = total*60 + v
	}
	if len(parts) == 2 {
		total *= 60
	}
	return int32(total), nil
}

// LoadFS reads a GTFS feed from a file system.
func LoadFS(fsys fs.FS, opt Options) (*Network, error) {
	if opt.MinChange < time.Second {
		return nil, errors.New("the minimum change time must be at least 1 second")
	}
	n := &Network{MinChange: int32(opt.MinChange / time.Second)}

	stopIndex := map[string]int32{}
	err := readTable(fsys, "stops.txt", true, []string{"stop_id"}, func(r *row) error {
		id := r.get("stop_id")
		if _, dup := stopIndex[id]; dup || id == "" {
			return r.errorf("empty or repeated stop_id %q", id)
		}
		s := Stop{ID: id, Name: r.get("stop_name"), Parent: r.get("parent_station")}
		lat, e1 := strconv.ParseFloat(r.get("stop_lat"), 64)
		lon, e2 := strconv.ParseFloat(r.get("stop_lon"), 64)
		if e1 == nil && e2 == nil {
			s.Lat, s.Lon, s.HasPos = lat, lon, true
		}
		stopIndex[id] = int32(len(n.Stops))
		n.Stops = append(n.Stops, s)
		return nil
	})
	if err != nil {
		return nil, err
	}

	routeName := map[string]string{}
	err = readTable(fsys, "routes.txt", true, []string{"route_id"}, func(r *row) error {
		name := r.get("route_short_name")
		if name == "" {
			name = r.get("route_long_name")
		}
		if name == "" {
			name = r.get("route_id")
		}
		routeName[r.get("route_id")] = name
		return nil
	})
	if err != nil {
		return nil, err
	}

	serviceIndex, err := loadCalendar(fsys, n)
	if err != nil {
		return nil, err
	}

	tripIndex := map[string]int{}
	err = readTable(fsys, "trips.txt", true, []string{"route_id", "service_id", "trip_id"}, func(r *row) error {
		id := r.get("trip_id")
		if _, dup := tripIndex[id]; dup || id == "" {
			return r.errorf("empty or repeated trip_id %q", id)
		}
		route, ok := routeName[r.get("route_id")]
		if !ok {
			return r.errorf("unknown route_id %q", r.get("route_id"))
		}
		service, ok := serviceIndex[r.get("service_id")]
		if !ok {
			return r.errorf("unknown service_id %q", r.get("service_id"))
		}
		tripIndex[id] = len(n.Trips)
		n.Trips = append(n.Trips, Trip{ID: id, Route: route, Headsign: r.get("trip_headsign"), Service: service})
		return nil
	})
	if err != nil {
		return nil, err
	}

	if err := loadStopTimes(fsys, n, stopIndex, tripIndex); err != nil {
		return nil, err
	}
	if err := loadFrequencies(fsys, n, tripIndex); err != nil {
		return nil, err
	}
	n.Trips = slices.DeleteFunc(n.Trips, func(t Trip) bool { return len(t.Times) < 2 })
	if err := loadTransfers(fsys, n, stopIndex, opt); err != nil {
		return nil, err
	}
	n.build()
	return n, nil
}

func loadCalendar(fsys fs.FS, n *Network) (map[string]int32, error) {
	index := map[string]int32{}
	get := func(id string) *Service {
		i, ok := index[id]
		if !ok {
			i = int32(len(n.Services))
			index[id] = i
			n.Services = append(n.Services, Service{ID: id, Added: map[int]bool{}, Removed: map[int]bool{}})
		}
		return &n.Services[i]
	}
	date := func(r *row, col string) (int, error) {
		d, err := time.Parse("20060102", r.get(col))
		if err != nil {
			return 0, r.errorf("bad date in %s: %q", col, r.get(col))
		}
		return dateNumber(d), nil
	}
	days := []string{"sunday", "monday", "tuesday", "wednesday", "thursday", "friday", "saturday"}
	cols := append([]string{"service_id", "start_date", "end_date"}, days...)
	err := readTable(fsys, "calendar.txt", false, cols, func(r *row) (err error) {
		s := get(r.get("service_id"))
		for i, d := range days {
			s.Weekdays[i] = r.get(d) == "1"
		}
		if s.Start, err = date(r, "start_date"); err != nil {
			return err
		}
		s.End, err = date(r, "end_date")
		return err
	})
	if err != nil {
		return nil, err
	}
	err = readTable(fsys, "calendar_dates.txt", false, []string{"service_id", "date", "exception_type"}, func(r *row) error {
		s := get(r.get("service_id"))
		d, err := date(r, "date")
		if err != nil {
			return err
		}
		switch r.get("exception_type") {
		case "1":
			s.Added[d] = true
		case "2":
			s.Removed[d] = true
		default:
			return r.errorf("exception_type must be 1 or 2")
		}
		return nil
	})
	if err != nil {
		return nil, err
	}
	if len(n.Services) == 0 {
		return nil, errors.New("no service days: calendar.txt or calendar_dates.txt is required")
	}
	return index, nil
}

type rawTime struct {
	StopTime
	seq            int
	hasArr, hasDep bool
}

func loadStopTimes(fsys fs.FS, n *Network, stops map[string]int32, trips map[string]int) error {
	raw := make([][]rawTime, len(n.Trips))
	cols := []string{"trip_id", "arrival_time", "departure_time", "stop_id", "stop_sequence"}
	err := readTable(fsys, "stop_times.txt", true, cols, func(r *row) error {
		ti, ok := trips[r.get("trip_id")]
		if !ok {
			return r.errorf("unknown trip_id %q", r.get("trip_id"))
		}
		var t rawTime
		var err error
		if t.Stop, ok = stops[r.get("stop_id")]; !ok {
			return r.errorf("unknown stop_id %q", r.get("stop_id"))
		}
		if t.seq, err = strconv.Atoi(r.get("stop_sequence")); err != nil {
			return r.errorf("bad stop_sequence %q", r.get("stop_sequence"))
		}
		if v := r.get("arrival_time"); v != "" {
			if t.Arr, err = parseTime(v); err != nil {
				return r.errorf("%v", err)
			}
			t.hasArr = true
		}
		if v := r.get("departure_time"); v != "" {
			if t.Dep, err = parseTime(v); err != nil {
				return r.errorf("%v", err)
			}
			t.hasDep = true
		}
		t.NoBoard = r.get("pickup_type") == "1"
		t.NoExit = r.get("drop_off_type") == "1"
		raw[ti] = append(raw[ti], t)
		return nil
	})
	if err != nil {
		return err
	}

	short, estimated := 0, 0
	for ti, rows := range raw {
		trip := &n.Trips[ti]
		if len(rows) < 2 {
			short++
			continue
		}
		slices.SortFunc(rows, func(a, b rawTime) int { return a.seq - b.seq })
		for i := range rows {
			t := &rows[i]
			if i > 0 && t.seq == rows[i-1].seq {
				return fmt.Errorf("stop_times.txt: trip %q repeats stop_sequence %d", trip.ID, t.seq)
			}
			if !t.hasArr && t.hasDep {
				t.Arr, t.hasArr = t.Dep, true
			}
			if !t.hasDep && t.hasArr {
				t.Dep, t.hasDep = t.Arr, true
			}
		}
		if !rows[0].hasArr || !rows[len(rows)-1].hasArr {
			return fmt.Errorf("stop_times.txt: trip %q needs times at its first and last stop", trip.ID)
		}
		// Spread untimed stops evenly between the timed ones around them.
		last := 0
		for i := 1; i < len(rows); i++ {
			if !rows[i].hasArr {
				continue
			}
			from, to := rows[last].Dep, rows[i].Arr
			for k := last + 1; k < i; k++ {
				at := from + int32(int64(to-from)*int64(k-last)/int64(i-last))
				rows[k].Arr, rows[k].Dep = at, at
				estimated++
			}
			last = i
		}
		trip.Times = make([]StopTime, len(rows))
		for i, t := range rows {
			if t.Dep < t.Arr || (i > 0 && t.Arr < rows[i-1].Dep) {
				return fmt.Errorf("stop_times.txt: trip %q goes back in time at stop_sequence %d (after midnight, write 24:00:00 and up)", trip.ID, t.seq)
			}
			trip.Times[i] = t.StopTime
		}
		raw[ti] = nil
	}
	if short > 0 {
		n.Warnings = append(n.Warnings, fmt.Sprintf("%d trips with fewer than 2 stops ignored", short))
	}
	if estimated > 0 {
		n.Warnings = append(n.Warnings, fmt.Sprintf("%d stop times were blank and have been estimated", estimated))
	}
	return nil
}

// loadFrequencies turns "every N minutes" trips into individual trips.
func loadFrequencies(fsys fs.FS, n *Network, trips map[string]int) error {
	var added []Trip
	replaced := map[int]bool{}
	approximate := false
	cols := []string{"trip_id", "start_time", "end_time", "headway_secs"}
	err := readTable(fsys, "frequencies.txt", false, cols, func(r *row) error {
		ti, ok := trips[r.get("trip_id")]
		if !ok {
			return r.errorf("unknown trip_id %q", r.get("trip_id"))
		}
		start, e1 := parseTime(r.get("start_time"))
		end, e2 := parseTime(r.get("end_time"))
		headway, e3 := strconv.Atoi(r.get("headway_secs"))
		if e1 != nil || e2 != nil || e3 != nil || headway <= 0 {
			return r.errorf("bad frequency")
		}
		replaced[ti] = true
		approximate = approximate || r.get("exact_times") != "1"
		base := n.Trips[ti]
		if len(base.Times) < 2 {
			return nil
		}
		for at := start; at < end; at += int32(headway) {
			shift := at - base.Times[0].Dep
			t := base
			t.ID = fmt.Sprintf("%s@%d", base.ID, at)
			t.Times = slices.Clone(base.Times)
			for i := range t.Times {
				t.Times[i].Arr += shift
				t.Times[i].Dep += shift
			}
			t.Times[0].Arr = max(0, t.Times[0].Arr)
			added = append(added, t)
		}
		return nil
	})
	if err != nil {
		return err
	}
	for ti := range replaced {
		n.Trips[ti].Times = nil // the template itself does not run
	}
	n.Trips = append(n.Trips, added...)
	if approximate {
		n.Warnings = append(n.Warnings, "some buses are given only as a frequency (exact_times=0): their times are approximate")
	}
	return nil
}

func loadTransfers(fsys fs.FS, n *Network, stops map[string]int32, opt Options) error {
	n.change = make([]int32, len(n.Stops))
	for i := range n.change {
		n.change[i] = n.MinChange
	}
	children := map[string][]int32{}
	for i, s := range n.Stops {
		if s.Parent != "" {
			children[s.Parent] = append(children[s.Parent], int32(i))
		}
	}
	// A station id in transfers.txt stands for all of its platforms.
	expand := func(id string) []int32 {
		if c := children[id]; len(c) > 0 {
			return c
		}
		if i, ok := stops[id]; ok {
			return []int32{i}
		}
		return nil
	}

	type pair struct{ a, b int32 }
	walks := map[pair]int32{} // -1 means forbidden
	// Defaults first, so that explicit rules override them.
	for _, group := range children {
		for _, a := range group {
			for _, b := range group {
				if a != b {
					walks[pair{a, b}] = n.MinChange
				}
			}
		}
	}
	if opt.WalkRadius > 0 {
		if opt.WalkSpeed <= 0 {
			return errors.New("walk speed must be positive")
		}
		nearby(n.Stops, opt.WalkRadius, func(a, b int32, metres float64) {
			s := max(n.MinChange, int32(math.Ceil(metres/opt.WalkSpeed)))
			if old, ok := walks[pair{a, b}]; !ok || s > old {
				walks[pair{a, b}] = s
			}
		})
	}

	ignored := 0
	err := readTable(fsys, "transfers.txt", false, []string{"from_stop_id", "to_stop_id"}, func(r *row) error {
		kind := r.get("transfer_type")
		// Rules for particular routes or trips, and stay-on-board rules, are
		// not supported.
		if r.get("from_route_id")+r.get("to_route_id")+r.get("from_trip_id")+r.get("to_trip_id") != "" || kind == "4" || kind == "5" {
			ignored++
			return nil
		}
		from, to := expand(r.get("from_stop_id")), expand(r.get("to_stop_id"))
		if from == nil || to == nil {
			return r.errorf("unknown stop in transfer")
		}
		seconds := n.MinChange
		if v := r.get("min_transfer_time"); v != "" {
			s, err := strconv.Atoi(v)
			if err != nil || s < 0 || s > daySeconds {
				return r.errorf("bad min_transfer_time %q", v)
			}
			seconds = max(seconds, int32(s))
		}
		if kind == "3" {
			seconds = -1
		}
		for _, a := range from {
			for _, b := range to {
				if a == b {
					n.change[a] = seconds
				} else {
					walks[pair{a, b}] = seconds
				}
			}
		}
		return nil
	})
	if err != nil {
		return err
	}
	if ignored > 0 {
		n.Warnings = append(n.Warnings, fmt.Sprintf("%d route/trip-specific or stay-on-board transfer rules ignored", ignored))
	}
	n.walks = make([][]Walk, len(n.Stops))
	for p, s := range walks {
		if s >= 0 {
			n.walks[p.a] = append(n.walks[p.a], Walk{p.b, s})
		}
	}
	for _, w := range n.walks {
		slices.SortFunc(w, func(a, b Walk) int { return int(a.To - b.To) })
	}
	return nil
}

func metresBetween(a, b Stop) float64 {
	const perDegree = 111_195.0
	dy := (a.Lat - b.Lat) * perDegree
	dx := (a.Lon - b.Lon) * perDegree * math.Cos((a.Lat+b.Lat)/2*math.Pi/180)
	return math.Hypot(dx, dy)
}

// nearby reports every ordered pair of stops within radius metres, using a grid
// so that large networks do not need an all-pairs comparison.
func nearby(stops []Stop, radius float64, fn func(a, b int32, metres float64)) {
	maxLat := 0.0
	for _, s := range stops {
		if s.HasPos {
			maxLat = max(maxLat, math.Abs(s.Lat))
		}
	}
	dLat := radius / 111_000
	dLon := dLat / max(0.01, math.Cos(maxLat*math.Pi/180))
	type cell struct{ y, x int }
	of := func(s Stop) cell { return cell{int(math.Floor(s.Lat / dLat)), int(math.Floor(s.Lon / dLon))} }
	grid := map[cell][]int32{}
	for i, s := range stops {
		if s.HasPos {
			grid[of(s)] = append(grid[of(s)], int32(i))
		}
	}
	for i, s := range stops {
		if !s.HasPos {
			continue
		}
		c := of(s)
		for y := c.y - 1; y <= c.y+1; y++ {
			for x := c.x - 1; x <= c.x+1; x++ {
				for _, j := range grid[cell{y, x}] {
					if m := metresBetween(s, stops[j]); int(j) != i && m <= radius {
						fn(int32(i), j, m)
					}
				}
			}
		}
	}
}
