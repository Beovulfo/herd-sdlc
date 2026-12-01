package main

import (
	"cmp"
	"encoding/csv"
	"errors"
	"fmt"
	"io"
	"io/fs"
	"slices"
	"strconv"
	"strings"
	"time"
)

const day = 86400

// Stop is a boarding point. Stops with the same parent_station share a Place,
// and passengers can change between them.
type Stop struct {
	ID, Name, Parent string
	Place            int32
}

type Trip struct {
	ID, Route, Headsign string
	Service             int32
	Approx              bool // headway-based: times are indicative
}

// Conn is one hop of one trip between two consecutive stops.
type Conn struct {
	Dep, Arr       int32 // seconds from the start of the service day
	From, To, Trip int32
	Board, Alight  bool // may passengers get on at From / off at To
	DepEst, ArrEst bool // time was interpolated
}

type Service struct {
	Weekdays   [7]bool
	Start, End string          // YYYYMMDD
	Except     map[string]bool // date -> runs
}

type Network struct {
	Stops       []Stop
	Trips       []Trip
	Conns       []Conn // sorted by departure; hops of one trip stay in travel order
	Services    []Service
	HasCalendar bool
	MaxTime     int32
	Warnings    []string
}

func (n *Network) Active(service int32, date time.Time) bool {
	if !n.HasCalendar {
		return true
	}
	s := &n.Services[service]
	d := date.Format("20060102")
	if runs, ok := s.Except[d]; ok {
		return runs
	}
	return s.Weekdays[date.Weekday()] && d >= s.Start && d <= s.End
}

// readCSV calls row for every record. get returns "" for absent columns.
func readCSV(f fs.FS, name string, required []string, row func(get func(string) string) error) error {
	file, err := f.Open(name)
	if err != nil {
		return err
	}
	defer file.Close()
	r := csv.NewReader(file)
	r.ReuseRecord = true
	r.FieldsPerRecord = -1
	r.TrimLeadingSpace = true
	header, err := r.Read()
	if err != nil {
		return fmt.Errorf("%s: cannot read header: %w", name, err)
	}
	cols := map[string]int{}
	for i, h := range header {
		cols[strings.TrimSpace(strings.TrimPrefix(h, "\ufeff"))] = i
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
		if err != nil {
			return fmt.Errorf("%s: %w", name, err)
		}
		if err := row(get); err != nil {
			line, _ := r.FieldPos(0)
			return fmt.Errorf("%s line %d: %w", name, line, err)
		}
	}
}

// parseTime reads H:MM or H:MM:SS; hours may exceed 23. Empty gives -1.
func parseTime(s string) (int32, error) {
	if s == "" {
		return -1, nil
	}
	p := strings.Split(s, ":")
	if len(p) == 2 || len(p) == 3 {
		var v [3]int
		ok := true
		for i := range p {
			x, err := strconv.Atoi(p[i])
			ok = ok && err == nil && x >= 0 && (i == 0 && x < 1000 || i > 0 && x < 60)
			v[i] = x
		}
		if ok {
			return int32(v[0]*3600 + v[1]*60 + v[2]), nil
		}
	}
	return 0, fmt.Errorf("bad time %q", s)
}

type stopTime struct {
	seq            int
	stop           int32
	arr, dep       int32
	board, alight  bool
	arrEst, depEst bool
}

// fill checks a trip's times and interpolates the blank ones evenly.
func fill(st []stopTime) error {
	for i := range st {
		s := &st[i]
		if i > 0 && s.seq == st[i-1].seq {
			return fmt.Errorf("stop_sequence %d appears twice", s.seq)
		}
		if s.arr < 0 {
			s.arr = s.dep
		}
		if s.dep < 0 {
			s.dep = s.arr
		}
	}
	if len(st) > 0 && (st[0].dep < 0 || st[len(st)-1].arr < 0) {
		return errors.New("first and last stop need a time")
	}
	last := 0
	for i := 1; i < len(st); i++ {
		if st[i].arr < 0 {
			continue
		}
		if st[i].arr < st[last].dep || st[i].dep < st[i].arr {
			return fmt.Errorf("times go backwards at stop_sequence %d", st[i].seq)
		}
		for j := last + 1; j < i; j++ {
			t := st[last].dep + int32(int64(st[i].arr-st[last].dep)*int64(j-last)/int64(i-last))
			st[j].arr, st[j].dep, st[j].arrEst, st[j].depEst = t, t, true, true
		}
		last = i
	}
	return nil
}

// Load reads a GTFS feed from a directory or an opened zip file.
func Load(f fs.FS) (*Network, error) {
	n := &Network{}
	stopIdx := map[string]int32{}
	err := readCSV(f, "stops.txt", []string{"stop_id"}, func(get func(string) string) error {
		id := get("stop_id")
		if _, dup := stopIdx[id]; dup || id == "" {
			return fmt.Errorf("empty or duplicate stop_id %q", id)
		}
		stopIdx[id] = int32(len(n.Stops))
		n.Stops = append(n.Stops, Stop{ID: id, Name: get("stop_name"), Parent: get("parent_station")})
		return nil
	})
	if err != nil {
		return nil, err
	}
	for i := range n.Stops {
		s := &n.Stops[i]
		s.Place = int32(i)
		if s.Parent != "" {
			p, ok := stopIdx[s.Parent]
			if !ok {
				return nil, fmt.Errorf("stops.txt: stop %q has unknown parent_station %q", s.ID, s.Parent)
			}
			s.Place = p
		}
	}

	routes := map[string]string{}
	err = readCSV(f, "routes.txt", []string{"route_id"}, func(get func(string) string) error {
		routes[get("route_id")] = cmp.Or(get("route_short_name"), get("route_long_name"), get("route_id"))
		return nil
	})
	if err != nil {
		return nil, err
	}

	services := map[string]int32{}
	defined := map[string]bool{}
	service := func(id string) int32 {
		i, ok := services[id]
		if !ok {
			i = int32(len(n.Services))
			services[id] = i
			n.Services = append(n.Services, Service{Except: map[string]bool{}})
		}
		return i
	}
	days := []string{"sunday", "monday", "tuesday", "wednesday", "thursday", "friday", "saturday"}
	err = readCSV(f, "calendar.txt", append([]string{"service_id", "start_date", "end_date"}, days...), func(get func(string) string) error {
		id := get("service_id")
		s := &n.Services[service(id)]
		defined[id] = true
		for i, d := range days {
			s.Weekdays[i] = get(d) == "1"
		}
		s.Start, s.End = get("start_date"), get("end_date")
		return nil
	})
	if err == nil {
		n.HasCalendar = true
	} else if !errors.Is(err, fs.ErrNotExist) {
		return nil, err
	}
	err = readCSV(f, "calendar_dates.txt", []string{"service_id", "date", "exception_type"}, func(get func(string) string) error {
		id, typ := get("service_id"), get("exception_type")
		if typ != "1" && typ != "2" {
			return fmt.Errorf("bad exception_type %q", typ)
		}
		n.Services[service(id)].Except[get("date")] = typ == "1"
		defined[id] = true
		return nil
	})
	if err == nil {
		n.HasCalendar = true
	} else if !errors.Is(err, fs.ErrNotExist) {
		return nil, err
	}

	tripIdx := map[string]int32{}
	err = readCSV(f, "trips.txt", []string{"trip_id", "route_id"}, func(get func(string) string) error {
		id, sid := get("trip_id"), get("service_id")
		if _, dup := tripIdx[id]; dup || id == "" {
			return fmt.Errorf("empty or duplicate trip_id %q", id)
		}
		route, ok := routes[get("route_id")]
		if !ok {
			return fmt.Errorf("unknown route_id %q", get("route_id"))
		}
		if n.HasCalendar && !defined[sid] {
			return fmt.Errorf("service_id %q is not in the calendar", sid)
		}
		tripIdx[id] = int32(len(n.Trips))
		n.Trips = append(n.Trips, Trip{ID: id, Route: route, Headsign: get("trip_headsign"), Service: service(sid)})
		return nil
	})
	if err != nil {
		return nil, err
	}

	times := make([][]stopTime, len(n.Trips))
	err = readCSV(f, "stop_times.txt", []string{"trip_id", "stop_id", "stop_sequence", "arrival_time", "departure_time"}, func(get func(string) string) error {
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
		arr, err := parseTime(get("arrival_time"))
		if err != nil {
			return err
		}
		dep, err := parseTime(get("departure_time"))
		if err != nil {
			return err
		}
		times[t] = append(times[t], stopTime{seq: seq, stop: s, arr: arr, dep: dep,
			board: get("pickup_type") != "1", alight: get("drop_off_type") != "1"})
		return nil
	})
	if err != nil {
		return nil, err
	}
	for t := range times {
		slices.SortFunc(times[t], func(a, b stopTime) int { return a.seq - b.seq })
		if err := fill(times[t]); err != nil {
			return nil, fmt.Errorf("stop_times.txt: trip %q: %w", n.Trips[t].ID, err)
		}
	}

	// frequencies.txt turns a trip into a template repeated every headway.
	type window struct{ start, end, headway int32 }
	freq := map[int32][]window{}
	err = readCSV(f, "frequencies.txt", []string{"trip_id", "start_time", "end_time", "headway_secs"}, func(get func(string) string) error {
		t, ok := tripIdx[get("trip_id")]
		if !ok {
			return fmt.Errorf("unknown trip_id %q", get("trip_id"))
		}
		start, err1 := parseTime(get("start_time"))
		end, err2 := parseTime(get("end_time"))
		h, err3 := strconv.Atoi(get("headway_secs"))
		if err1 != nil || err2 != nil || err3 != nil || start < 0 || end < 0 || h <= 0 {
			return errors.New("bad frequency entry")
		}
		freq[t] = append(freq[t], window{start, end, int32(h)})
		if get("exact_times") != "1" {
			n.Trips[t].Approx = true
		}
		return nil
	})
	if err != nil && !errors.Is(err, fs.ErrNotExist) {
		return nil, err
	}

	add := func(trip int32, st []stopTime, shift int32) {
		for i := 1; i < len(st); i++ {
			a, b := st[i-1], st[i]
			c := Conn{Dep: a.dep + shift, Arr: b.arr + shift, From: a.stop, To: b.stop, Trip: trip,
				Board: a.board, Alight: b.alight, DepEst: a.depEst, ArrEst: b.arrEst}
			n.MaxTime = max(n.MaxTime, c.Arr)
			n.Conns = append(n.Conns, c)
		}
	}
	base := len(n.Trips)
	for t := 0; t < base; t++ {
		st := times[t]
		w, repeated := freq[int32(t)]
		if !repeated {
			add(int32(t), st, 0)
			continue
		}
		for _, f := range w {
			for start := f.start; start < f.end && len(st) > 0; start += f.headway {
				id := int32(len(n.Trips)) // each departure is a separate bus
				n.Trips = append(n.Trips, n.Trips[t])
				add(id, st, start-st[0].dep)
			}
		}
	}
	// Stable: a trip's zero-duration hops must stay in travel order.
	slices.SortStableFunc(n.Conns, func(a, b Conn) int { return int(a.Dep - b.Dep) })

	if _, err := fs.Stat(f, "transfers.txt"); err == nil {
		n.Warnings = append(n.Warnings, "transfers.txt is ignored: no walking between stops; --change applies everywhere")
	}
	if len(n.Conns) == 0 {
		return nil, errors.New("the feed contains no bus movements")
	}
	return n, nil
}
