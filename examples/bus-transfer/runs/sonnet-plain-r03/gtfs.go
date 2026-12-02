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
	"time"
)

const day = 24 * 3600

// Stop is one entry of stops.txt.
type Stop struct{ ID, Name, Parent string }

// Feed is a loaded timetable for one query date.
type Feed struct {
	Net      *Network
	Stops    []Stop
	Warnings []string
	byID     map[string]int32
	byName   map[string][]int32
	children map[string][]int32
	served   []bool
}

// table calls fn for every data row of a GTFS file. get returns "" for
// columns the file does not have.
func table(fsys fs.FS, name string, required []string, fn func(get func(string) string) error) error {
	f, err := fsys.Open(name)
	if err != nil {
		return err
	}
	defer f.Close()
	br := bufio.NewReaderSize(f, 1<<16)
	if b, _ := br.Peek(3); string(b) == "\xEF\xBB\xBF" {
		br.Discard(3)
	}
	r := csv.NewReader(br)
	r.ReuseRecord = true
	r.FieldsPerRecord = -1
	r.TrimLeadingSpace = true
	head, err := r.Read()
	if err != nil {
		return fmt.Errorf("%s: cannot read header: %w", name, err)
	}
	col := map[string]int{}
	for i, h := range head {
		col[strings.TrimSpace(h)] = i
	}
	for _, c := range required {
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
		if err := fn(get); err != nil {
			line, _ := r.FieldPos(0)
			return fmt.Errorf("%s line %d: %w", name, line, err)
		}
	}
}

// parseTime reads H:MM or H:MM:SS; hours may exceed 23.
func parseTime(s string) (int32, error) {
	parts := strings.Split(s, ":")
	bad := fmt.Errorf("bad time %q (want HH:MM or HH:MM:SS)", s)
	if len(parts) < 2 || len(parts) > 3 {
		return 0, bad
	}
	var v [3]int
	for i, p := range parts {
		n, err := strconv.Atoi(p)
		if err != nil || n < 0 || (i > 0 && (n > 59 || len(p) != 2)) || n > 999 {
			return 0, bad
		}
		v[i] = n
	}
	return int32(v[0]*3600 + v[1]*60 + v[2]), nil
}

type rawCall struct {
	seq int
	Call
}

// Load reads a GTFS directory or .zip and builds the network for a date. It
// includes the previous day's trips that run past midnight, the date itself,
// and the following day.
func Load(path string, date time.Time) (*Feed, error) {
	info, err := os.Stat(path)
	if err != nil {
		return nil, err
	}
	if info.IsDir() {
		return load(os.DirFS(path), date)
	}
	z, err := zip.OpenReader(path)
	if err != nil {
		return nil, fmt.Errorf("%s is neither a directory nor a zip file: %w", path, err)
	}
	defer z.Close()
	return load(z, date)
}

func load(fsys fs.FS, date time.Time) (*Feed, error) {
	f := &Feed{byID: map[string]int32{}, byName: map[string][]int32{}, children: map[string][]int32{}}

	err := table(fsys, "stops.txt", []string{"stop_id"}, func(get func(string) string) error {
		s := Stop{strings.Clone(get("stop_id")), strings.Clone(get("stop_name")), strings.Clone(get("parent_station"))}
		if _, dup := f.byID[s.ID]; dup {
			return fmt.Errorf("duplicate stop_id %q", s.ID)
		}
		i := int32(len(f.Stops))
		f.byID[s.ID] = i
		f.byName[strings.ToLower(s.Name)] = append(f.byName[strings.ToLower(s.Name)], i)
		if s.Parent != "" {
			f.children[s.Parent] = append(f.children[s.Parent], i)
		}
		f.Stops = append(f.Stops, s)
		return nil
	})
	if err != nil {
		return nil, err
	}

	routes := map[string]string{}
	err = table(fsys, "routes.txt", []string{"route_id"}, func(get func(string) string) error {
		name := get("route_short_name")
		if name == "" {
			name = get("route_long_name")
		}
		if name == "" {
			name = get("route_id")
		}
		routes[strings.Clone(get("route_id"))] = strings.Clone(name)
		return nil
	})
	if err != nil {
		return nil, err
	}

	services, hasCalendar, err := loadCalendar(fsys, date)
	if err != nil {
		return nil, err
	}

	var trips []Trip
	var tripService []string
	tripIdx := map[string]int{}
	err = table(fsys, "trips.txt", []string{"trip_id", "route_id"}, func(get func(string) string) error {
		id := strings.Clone(get("trip_id"))
		route, ok := routes[get("route_id")]
		if !ok {
			return fmt.Errorf("unknown route_id %q", get("route_id"))
		}
		if _, dup := tripIdx[id]; dup {
			return fmt.Errorf("duplicate trip_id %q", id)
		}
		tripIdx[id] = len(trips)
		trips = append(trips, Trip{ID: id, Route: route, Headsign: strings.Clone(get("trip_headsign"))})
		tripService = append(tripService, strings.Clone(get("service_id")))
		return nil
	})
	if err != nil {
		return nil, err
	}

	calls := make([][]rawCall, len(trips))
	err = table(fsys, "stop_times.txt", []string{"trip_id", "stop_id", "stop_sequence", "arrival_time", "departure_time"}, func(get func(string) string) error {
		t, ok := tripIdx[get("trip_id")]
		if !ok {
			return fmt.Errorf("unknown trip_id %q", get("trip_id"))
		}
		s, ok := f.byID[get("stop_id")]
		if !ok {
			return fmt.Errorf("unknown stop_id %q", get("stop_id"))
		}
		seq, err := strconv.Atoi(get("stop_sequence"))
		if err != nil {
			return fmt.Errorf("bad stop_sequence %q", get("stop_sequence"))
		}
		arr, dep := get("arrival_time"), get("departure_time")
		if arr == "" {
			arr = dep
		}
		if dep == "" {
			dep = arr
		}
		c := rawCall{seq, Call{Stop: s, Arr: -1, Dep: -1,
			NoBoard: get("pickup_type") == "1", NoAlight: get("drop_off_type") == "1"}}
		if arr != "" {
			if c.Arr, err = parseTime(arr); err != nil {
				return err
			}
			if c.Dep, err = parseTime(dep); err != nil {
				return err
			}
		}
		calls[t] = append(calls[t], c)
		return nil
	})
	if err != nil {
		return nil, err
	}

	f.served = make([]bool, len(f.Stops))
	interpolated := 0
	for t := range trips {
		rc := calls[t]
		slices.SortFunc(rc, func(a, b rawCall) int { return a.seq - b.seq })
		cs := make([]Call, len(rc))
		for i := range rc {
			if i > 0 && rc[i].seq == rc[i-1].seq {
				return nil, fmt.Errorf("stop_times.txt: trip %q repeats stop_sequence %d", trips[t].ID, rc[i].seq)
			}
			cs[i] = rc[i].Call
		}
		n, err := fillTimes(cs)
		if err != nil {
			return nil, fmt.Errorf("stop_times.txt: trip %q: %w", trips[t].ID, err)
		}
		interpolated += n
		trips[t].Calls = cs
		calls[t] = nil
	}
	if interpolated > 0 {
		f.Warnings = append(f.Warnings, fmt.Sprintf("%d stop times were blank and have been estimated between timed stops", interpolated))
	}

	offsets, err := loadFrequencies(fsys, tripIdx, trips)
	if err != nil {
		return nil, err
	}

	var runs []Run
	today := 0
	for d := -1; d <= 1; d++ {
		active := services[d+1]
		for t := range trips {
			cs := trips[t].Calls
			if len(cs) < 2 || (hasCalendar && !active[tripService[t]]) {
				continue
			}
			off, freq := offsets[t]
			if !freq {
				off = []int32{0}
			}
			for _, o := range off {
				o += int32(d * day)
				if d < 0 && cs[len(cs)-1].Arr+o < 0 {
					continue // finished before the query date began
				}
				runs = append(runs, Run{int32(t), o})
				if d == 0 {
					today++
				}
				for _, c := range cs {
					f.served[c.Stop] = true
				}
			}
		}
	}
	if today == 0 {
		f.Warnings = append(f.Warnings, "no trips are scheduled on "+date.Format("2006-01-02")+"; check that the feed covers this date")
	}
	if _, err := fs.Stat(fsys, "transfers.txt"); err == nil {
		f.Warnings = append(f.Warnings, "transfers.txt is ignored: changes happen only at the same stop")
	}
	f.Net = NewNetwork(len(f.Stops), trips, runs)
	return f, nil
}

// fillTimes estimates blank times (evenly between timed neighbours) and
// rejects timetables that go backwards. It returns how many were estimated.
func fillTimes(cs []Call) (int, error) {
	if len(cs) == 0 {
		return 0, nil
	}
	if cs[0].Arr < 0 || cs[len(cs)-1].Arr < 0 {
		return 0, errors.New("first and last stop must have times")
	}
	filled, last := 0, 0
	for i := 1; i < len(cs); i++ {
		if cs[i].Arr < 0 {
			continue
		}
		a, b := cs[last].Dep, cs[i].Arr
		for j := last + 1; j < i; j++ {
			t := a + int32(int64(b-a)*int64(j-last)/int64(i-last))
			cs[j].Arr, cs[j].Dep = t, t
			filled++
		}
		last = i
	}
	prev := int32(0)
	for _, c := range cs {
		if c.Arr < prev || c.Dep < c.Arr {
			return 0, errors.New("times go backwards (use 24:00 and above after midnight)")
		}
		prev = c.Dep
	}
	return filled, nil
}

// loadCalendar returns the active service_ids for date-1, date and date+1.
// A feed with no calendar files runs every trip every day.
func loadCalendar(fsys fs.FS, date time.Time) (active [3]map[string]bool, found bool, err error) {
	var dates [3]string
	var days [3]string
	for i := range active {
		d := date.AddDate(0, 0, i-1)
		active[i] = map[string]bool{}
		dates[i] = d.Format("20060102")
		days[i] = strings.ToLower(d.Weekday().String())
	}
	err = table(fsys, "calendar.txt", []string{"service_id", "start_date", "end_date"}, func(get func(string) string) error {
		for i := range active {
			if get(days[i]) == "1" && get("start_date") <= dates[i] && dates[i] <= get("end_date") {
				active[i][strings.Clone(get("service_id"))] = true
			}
		}
		return nil
	})
	if err == nil {
		found = true
	} else if !errors.Is(err, fs.ErrNotExist) {
		return
	}
	err = table(fsys, "calendar_dates.txt", []string{"service_id", "date", "exception_type"}, func(get func(string) string) error {
		for i := range active {
			if get("date") != dates[i] {
				continue
			}
			switch get("exception_type") {
			case "1":
				active[i][strings.Clone(get("service_id"))] = true
			case "2":
				delete(active[i], get("service_id"))
			}
		}
		return nil
	})
	if err == nil {
		found = true
	} else if errors.Is(err, fs.ErrNotExist) {
		err = nil
	}
	return
}

// loadFrequencies turns headway-based trips into the time shifts of each run.
func loadFrequencies(fsys fs.FS, tripIdx map[string]int, trips []Trip) (map[int][]int32, error) {
	offsets := map[int][]int32{}
	err := table(fsys, "frequencies.txt", []string{"trip_id", "start_time", "end_time", "headway_secs"}, func(get func(string) string) error {
		t, ok := tripIdx[get("trip_id")]
		if !ok {
			return fmt.Errorf("unknown trip_id %q", get("trip_id"))
		}
		start, err := parseTime(get("start_time"))
		if err != nil {
			return err
		}
		end, err := parseTime(get("end_time"))
		if err != nil {
			return err
		}
		headway, err := strconv.Atoi(get("headway_secs"))
		if err != nil || headway <= 0 {
			return fmt.Errorf("bad headway_secs %q", get("headway_secs"))
		}
		if len(trips[t].Calls) == 0 {
			return nil
		}
		for s := int(start); s < int(end); s += headway {
			offsets[t] = append(offsets[t], int32(s)-trips[t].Calls[0].Dep)
		}
		return nil
	})
	if errors.Is(err, fs.ErrNotExist) {
		err = nil
	}
	return offsets, err
}

// Find resolves what a person typed: a stop_id, or else an exact stop name
// (any letter case). A station stands for all of its platforms.
func (f *Feed) Find(q string) ([]int32, error) {
	q = strings.TrimSpace(q)
	i, ok := f.byID[q]
	if !ok {
		m := f.byName[strings.ToLower(q)]
		// A station and its own platforms often share a name.
		var top []int32
		for _, s := range m {
			p, has := f.byID[f.Stops[s].Parent]
			if !has || !slices.Contains(m, p) {
				top = append(top, s)
			}
		}
		switch {
		case len(top) == 1:
			i = top[0]
		case len(top) > 1:
			return nil, fmt.Errorf("%d stops are called %q; use one of these stop IDs: %s", len(top), q, f.list(top))
		default:
			var like []int32
			for s, st := range f.Stops {
				if q != "" && len(like) < 10 && strings.Contains(strings.ToLower(st.Name), strings.ToLower(q)) {
					like = append(like, int32(s))
				}
			}
			if len(like) > 0 {
				return nil, fmt.Errorf("unknown stop %q; did you mean: %s", q, f.list(like))
			}
			return nil, fmt.Errorf("unknown stop %q", q)
		}
	}
	return append([]int32{i}, f.children[f.Stops[i].ID]...), nil
}

func (f *Feed) list(stops []int32) string {
	var s []string
	for _, i := range stops {
		s = append(s, fmt.Sprintf("%s (%s)", f.Stops[i].ID, f.Stops[i].Name))
	}
	return strings.Join(s, ", ")
}
