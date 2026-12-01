package main

import (
	"archive/zip"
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

const (
	day   = 86400
	never = int32(1<<31 - 1)
)

type Stop struct {
	ID, Name, Parent string
	Station          bool
}

// Call is one visit of a trip to a stop. Times are seconds after the start of the service day.
type Call struct {
	Stop           int32
	Arr, Dep       int32
	NoPick, NoDrop bool
}

type Trip struct {
	ID, Route, Headsign string
	Service             int32
	Approx              bool // headway-based (frequencies.txt with exact_times=0)
	Calls               []Call
}

// Pattern is a set of trips with identical stops and boarding rules in which no
// trip overtakes another, so the first catchable trip is always the best one.
type Pattern struct {
	Calls []Call // stops and flags (times unused)
	Trips []*Trip
}

type patPos struct{ pat, pos int32 }

type Walk struct {
	To    int32
	Ride  int32 // seconds from alighting until a bus can be boarded at To
	Plain int32 // seconds on foot, for the start and end of a journey
}

type Service struct {
	weekdays   [7]bool
	start, end string
	except     map[string]bool // date -> added (true) or removed (false)
}

func (s *Service) runs(d time.Time) bool {
	key := d.Format("20060102")
	if v, ok := s.except[key]; ok {
		return v
	}
	return s.weekdays[d.Weekday()] && key >= s.start && key <= s.end
}

type Network struct {
	Stops       []Stop
	stopIndex   map[string]int32
	Patterns    []*Pattern
	at          [][]patPos // patterns calling at each stop
	walks       [][]Walk
	change      []int32 // seconds needed to change bus at the same stop
	services    []*Service
	hasCalendar bool
	maxTime     int32
	Trips       int
	Warnings    []string
}

// table streams a CSV file, giving each row as a lookup by column name.
func table(fsys fs.FS, name string, required []string, row func(get func(string) string) error) (bool, error) {
	f, err := fsys.Open(name)
	if errors.Is(err, fs.ErrNotExist) {
		return false, nil
	}
	if err != nil {
		return false, err
	}
	defer f.Close()
	r := csv.NewReader(f)
	r.ReuseRecord = true
	r.FieldsPerRecord = -1
	r.TrimLeadingSpace = true
	head, err := r.Read()
	if err != nil {
		return true, fmt.Errorf("%s: cannot read header: %w", name, err)
	}
	cols := map[string]int{}
	for i, h := range head {
		cols[strings.TrimSpace(strings.TrimPrefix(h, "\ufeff"))] = i
	}
	for _, c := range required {
		if _, ok := cols[c]; !ok {
			return true, fmt.Errorf("%s: missing column %q", name, c)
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
			return true, nil
		}
		if err != nil {
			return true, fmt.Errorf("%s: %w", name, err)
		}
		if err := row(get); err != nil {
			line, _ := r.FieldPos(0)
			return true, fmt.Errorf("%s line %d: %w", name, line, err)
		}
	}
}

// parseTime reads H:MM or H:MM:SS; hours may exceed 23 (after midnight).
func parseTime(s string) (int32, error) {
	p := strings.Split(s, ":")
	if len(p) == 2 {
		p = append(p, "0")
	}
	if len(p) != 3 {
		return 0, fmt.Errorf("bad time %q", s)
	}
	var v [3]int
	for i := range p {
		n, err := strconv.Atoi(p[i])
		if err != nil || n < 0 || (i > 0 && n > 59) || n > 240 {
			return 0, fmt.Errorf("bad time %q", s)
		}
		v[i] = n
	}
	return int32(v[0]*3600 + v[1]*60 + v[2]), nil
}

type rawCall struct {
	Call
	seq    int
	noTime bool
}

type headway struct {
	start, end, every int32
	approx            bool
}

// Load reads a GTFS feed from a directory or a .zip file. minChange is the least
// number of seconds a passenger needs to change buses.
func Load(path string, minChange int32) (*Network, error) {
	st, err := os.Stat(path)
	if err != nil {
		return nil, err
	}
	if st.IsDir() {
		return load(os.DirFS(path), minChange)
	}
	z, err := zip.OpenReader(path)
	if err != nil {
		return nil, fmt.Errorf("%s: %w", path, err)
	}
	defer z.Close()
	return load(z, minChange)
}

func load(fsys fs.FS, minChange int32) (*Network, error) {
	n := &Network{stopIndex: map[string]int32{}}
	must := func(name string, cols []string, row func(func(string) string) error) error {
		found, err := table(fsys, name, cols, row)
		if err == nil && !found {
			err = fmt.Errorf("required file %s not found", name)
		}
		return err
	}

	if err := must("stops.txt", []string{"stop_id"}, func(g func(string) string) error {
		id := g("stop_id")
		if _, dup := n.stopIndex[id]; dup {
			return fmt.Errorf("duplicate stop_id %q", id)
		}
		n.stopIndex[id] = int32(len(n.Stops))
		n.Stops = append(n.Stops, Stop{ID: id, Name: g("stop_name"), Parent: g("parent_station"), Station: g("location_type") == "1"})
		return nil
	}); err != nil {
		return nil, err
	}

	routes := map[string]string{}
	if err := must("routes.txt", []string{"route_id"}, func(g func(string) string) error {
		name := g("route_short_name")
		if name == "" {
			name = g("route_long_name")
		}
		if name == "" {
			name = g("route_id")
		}
		routes[g("route_id")] = name
		return nil
	}); err != nil {
		return nil, err
	}

	serviceIndex := map[string]int32{}
	service := func(id string) int32 {
		i, ok := serviceIndex[id]
		if !ok {
			i = int32(len(n.services))
			serviceIndex[id] = i
			n.services = append(n.services, &Service{except: map[string]bool{}})
		}
		return i
	}
	found, err := table(fsys, "calendar.txt", []string{"service_id", "start_date", "end_date"}, func(g func(string) string) error {
		s := n.services[service(g("service_id"))]
		for i, d := range []string{"sunday", "monday", "tuesday", "wednesday", "thursday", "friday", "saturday"} {
			s.weekdays[i] = g(d) == "1"
		}
		s.start, s.end = g("start_date"), g("end_date")
		return nil
	})
	if err != nil {
		return nil, err
	}
	n.hasCalendar = found
	found, err = table(fsys, "calendar_dates.txt", []string{"service_id", "date", "exception_type"}, func(g func(string) string) error {
		n.services[service(g("service_id"))].except[g("date")] = g("exception_type") == "1"
		return nil
	})
	if err != nil {
		return nil, err
	}
	n.hasCalendar = n.hasCalendar || found

	var trips []*Trip
	tripIndex := map[string]int{}
	if err := must("trips.txt", []string{"route_id", "service_id", "trip_id"}, func(g func(string) string) error {
		id := g("trip_id")
		route, ok := routes[g("route_id")]
		if !ok {
			return fmt.Errorf("trip %q uses unknown route %q", id, g("route_id"))
		}
		if _, dup := tripIndex[id]; dup {
			return fmt.Errorf("duplicate trip_id %q", id)
		}
		tripIndex[id] = len(trips)
		trips = append(trips, &Trip{ID: strings.Clone(id), Route: route, Headsign: strings.Clone(g("trip_headsign")), Service: service(g("service_id"))})
		return nil
	}); err != nil {
		return nil, err
	}

	calls := make([][]rawCall, len(trips))
	if err := must("stop_times.txt", []string{"trip_id", "stop_id", "stop_sequence", "arrival_time", "departure_time"}, func(g func(string) string) error {
		t, ok := tripIndex[g("trip_id")]
		if !ok {
			return fmt.Errorf("unknown trip %q", g("trip_id"))
		}
		s, ok := n.stopIndex[g("stop_id")]
		if !ok {
			return fmt.Errorf("unknown stop %q", g("stop_id"))
		}
		seq, err := strconv.Atoi(g("stop_sequence"))
		if err != nil {
			return fmt.Errorf("bad stop_sequence %q", g("stop_sequence"))
		}
		c := rawCall{Call: Call{Stop: s, NoPick: g("pickup_type") == "1", NoDrop: g("drop_off_type") == "1"}, seq: seq}
		a, d := g("arrival_time"), g("departure_time")
		if a == "" {
			a = d
		}
		if d == "" {
			d = a
		}
		if a == "" {
			c.noTime = true
		} else {
			if c.Arr, err = parseTime(a); err != nil {
				return err
			}
			if c.Dep, err = parseTime(d); err != nil {
				return err
			}
		}
		calls[t] = append(calls[t], c)
		return nil
	}); err != nil {
		return nil, err
	}

	freq := map[int][]headway{}
	if _, err := table(fsys, "frequencies.txt", []string{"trip_id", "start_time", "end_time", "headway_secs"}, func(g func(string) string) error {
		t, ok := tripIndex[g("trip_id")]
		if !ok {
			return fmt.Errorf("unknown trip %q", g("trip_id"))
		}
		a, err1 := parseTime(g("start_time"))
		b, err2 := parseTime(g("end_time"))
		h, err3 := strconv.Atoi(g("headway_secs"))
		if err1 != nil || err2 != nil || err3 != nil || h <= 0 {
			return errors.New("bad frequency row")
		}
		freq[t] = append(freq[t], headway{a, b, int32(h), g("exact_times") != "1"})
		return nil
	}); err != nil {
		return nil, err
	}

	groups := map[string][]*Trip{}
	var keys []string // keeps pattern order, and so results, deterministic
	skipped := map[string]int{}
	var key []byte
	for i, t := range trips {
		cs, why := cleanCalls(calls[i])
		calls[i] = nil
		if why != "" {
			skipped[why]++
			continue
		}
		key = key[:0]
		for _, c := range cs {
			key = strconv.AppendInt(key, int64(c.Stop), 36)
			key = append(key, mark(c.NoPick), mark(c.NoDrop), ',')
		}
		k := string(key)
		if _, ok := groups[k]; !ok {
			keys = append(keys, k)
		}
		add := func(t *Trip) {
			groups[k] = append(groups[k], t)
			n.Trips++
			n.maxTime = max(n.maxTime, t.Calls[len(t.Calls)-1].Dep)
		}
		hs, ok := freq[i]
		if !ok {
			t.Calls = cs
			add(t)
			continue
		}
		for _, h := range hs {
			for start := h.start; start < h.end; start += h.every {
				c := *t
				c.Approx = h.approx
				c.Calls = slices.Clone(cs)
				for j := range c.Calls {
					c.Calls[j].Arr += start - cs[0].Dep
					c.Calls[j].Dep += start - cs[0].Dep
				}
				c.Calls[0].Arr = c.Calls[0].Dep
				add(&c)
			}
		}
	}
	for why, c := range skipped {
		n.Warnings = append(n.Warnings, fmt.Sprintf("skipped %d trip(s): %s", c, why))
	}

	n.at = make([][]patPos, len(n.Stops))
	for _, k := range keys {
		for _, p := range splitFIFO(groups[k]) {
			id := int32(len(n.Patterns))
			n.Patterns = append(n.Patterns, p)
			for pos, c := range p.Calls {
				n.at[c.Stop] = append(n.at[c.Stop], patPos{id, int32(pos)})
			}
		}
	}
	return n, n.loadWalks(fsys, minChange)
}

func mark(b bool) byte {
	if b {
		return '!'
	}
	return '.'
}

// cleanCalls orders a trip's calls, fills in untimed stops and rejects unusable trips.
func cleanCalls(raw []rawCall) ([]Call, string) {
	if len(raw) < 2 {
		return nil, "fewer than two stops"
	}
	slices.SortStableFunc(raw, func(a, b rawCall) int { return a.seq - b.seq })
	if raw[0].noTime || raw[len(raw)-1].noTime {
		return nil, "first or last stop has no time"
	}
	last := 0
	for i := 1; i < len(raw); i++ {
		if raw[i].noTime {
			continue
		}
		// Spread untimed stops evenly between the timed ones around them.
		from, to := raw[last].Dep, raw[i].Arr
		for j := last + 1; j < i; j++ {
			v := from + int32(int64(to-from)*int64(j-last)/int64(i-last))
			raw[j].Arr, raw[j].Dep = v, v
		}
		last = i
	}
	out := make([]Call, len(raw))
	for i, c := range raw {
		if c.Dep < c.Arr || (i > 0 && c.Arr < raw[i-1].Dep) {
			return nil, "times go backwards"
		}
		out[i] = c.Call
	}
	return out, ""
}

func splitFIFO(trips []*Trip) []*Pattern {
	slices.SortStableFunc(trips, func(a, b *Trip) int {
		for i := range a.Calls {
			if d := a.Calls[i].Dep - b.Calls[i].Dep; d != 0 {
				return int(d)
			}
			if d := a.Calls[i].Arr - b.Calls[i].Arr; d != 0 {
				return int(d)
			}
		}
		return 0
	})
	var out []*Pattern
next:
	for _, t := range trips {
		for _, p := range out {
			prev := p.Trips[len(p.Trips)-1]
			ok := true
			for i := range t.Calls {
				if t.Calls[i].Arr < prev.Calls[i].Arr || t.Calls[i].Dep < prev.Calls[i].Dep {
					ok = false
					break
				}
			}
			if ok {
				p.Trips = append(p.Trips, t)
				continue next
			}
		}
		out = append(out, &Pattern{Calls: t.Calls, Trips: []*Trip{t}})
	}
	return out
}

// loadWalks builds the links between stops: platforms of one station, plus transfers.txt.
func (n *Network) loadWalks(fsys fs.FS, minChange int32) error {
	children := map[string][]int32{}
	for i, s := range n.Stops {
		if s.Parent != "" {
			children[s.Parent] = append(children[s.Parent], int32(i))
		}
	}
	type pair struct{ from, to int32 }
	links := map[pair]Walk{}
	for _, c := range children {
		for _, a := range c {
			for _, b := range c {
				if a != b {
					links[pair{a, b}] = Walk{b, minChange, minChange}
				}
			}
		}
	}
	n.change = make([]int32, len(n.Stops))
	for i := range n.change {
		n.change[i] = minChange
	}

	type rule struct {
		from, to string
		kind     string
		secs     int32
	}
	var broad, exact []rule // station-level rules first, so stop-level rules win
	ignored := 0
	if _, err := table(fsys, "transfers.txt", []string{"from_stop_id", "to_stop_id"}, func(g func(string) string) error {
		r := rule{from: g("from_stop_id"), to: g("to_stop_id"), kind: g("transfer_type"), secs: -1}
		if g("from_route_id")+g("to_route_id")+g("from_trip_id")+g("to_trip_id") != "" || r.kind == "4" || r.kind == "5" {
			ignored++
			return nil
		}
		for _, id := range []string{r.from, r.to} {
			if _, ok := n.stopIndex[id]; !ok {
				return fmt.Errorf("unknown stop %q", id)
			}
		}
		if v := g("min_transfer_time"); v != "" {
			s, err := strconv.Atoi(v)
			if err != nil || s < 0 || s > day {
				return fmt.Errorf("bad min_transfer_time %q", v)
			}
			r.secs = int32(s)
		}
		if len(children[r.from])+len(children[r.to]) > 0 {
			broad = append(broad, r)
		} else {
			exact = append(exact, r)
		}
		return nil
	}); err != nil {
		return err
	}
	if ignored > 0 {
		n.Warnings = append(n.Warnings, fmt.Sprintf("ignored %d route/trip-specific or in-seat transfer rule(s)", ignored))
	}
	expand := func(id string) []int32 {
		if c := children[id]; len(c) > 0 {
			return c
		}
		return []int32{n.stopIndex[id]}
	}
	for _, r := range append(broad, exact...) {
		for _, a := range expand(r.from) {
			for _, b := range expand(r.to) {
				w := Walk{To: b, Ride: max(r.secs, minChange), Plain: r.secs}
				if r.secs < 0 {
					w.Plain = minChange
				}
				switch {
				case a == b && r.kind == "3":
					n.change[a] = never
				case a == b:
					n.change[a] = w.Ride
				case r.kind == "3":
					delete(links, pair{a, b})
				default:
					links[pair{a, b}] = w
				}
			}
		}
	}
	n.walks = make([][]Walk, len(n.Stops))
	for p, w := range links {
		n.walks[p.from] = append(n.walks[p.from], w)
	}
	for _, w := range n.walks {
		slices.SortFunc(w, func(a, b Walk) int { return int(a.To - b.To) })
	}
	return nil
}
