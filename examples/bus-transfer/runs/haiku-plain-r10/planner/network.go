package planner

import (
	"fmt"
	"strconv"
	"strings"
	"sync"
	"time"
)

// Day is a calendar date counted in days since 1970-01-01.
type Day int32

const (
	secondsPerDay = 86400
	// maxTod bounds how late in a service day a connection may depart (48h).
	// GTFS trips that run past midnight carry times such as 25:10:00.
	maxTod = 2 * secondsPerDay
)

// Connection flags.
const (
	flagBoard  uint8 = 1 << iota // passengers may board at the connection's From stop
	flagAlight                   // passengers may alight at the connection's To stop
)

// Stop is a place where buses stop.
type Stop struct {
	ID, Name string
	Lat, Lon float64
}

// Conn is an elementary connection: one vehicle run between two consecutive
// stops of a trip. Connections are the unit the search scans.
type Conn struct {
	From, To int32
	Dep, Arr int32 // seconds after midnight of the service day; may exceed 86400
	Trip     int32
	Flags    uint8
}

// footpath is a walk between two stops that are close together.
type footpath struct {
	To  int32
	Dur int32 // seconds
}

type tripInfo struct {
	ID, Headsign string
	Route        int32
	Service      int32
}

type exKey struct {
	svc int32
	day Day
}

type service struct {
	ID          string
	HasCalendar bool
	Weekdays    [7]bool // index 0 = Sunday, as in time.Weekday
	Start, End  Day
}

// runsOn reports whether the service operates on day d (calendar_dates overrides calendar.txt).
func (s *service) runsOn(idx int32, d Day, wd int, exc map[exKey]bool) bool {
	if v, ok := exc[exKey{idx, d}]; ok {
		return v
	}
	return s.HasCalendar && s.Weekdays[wd] && d >= s.Start && d <= s.End
}

// Network is an in-memory timetable, ready for journey queries. It is safe for
// concurrent queries as long as each goroutine uses its own Searcher.
type Network struct {
	Stops  []Stop
	Routes []string // display name per route

	trips      []tripInfo
	services   []service
	exceptions map[exKey]bool
	conns      []Conn // sorted by Dep
	foot       [][]footpath
	used       []bool  // stop served by at least one trip
	comp       []int32 // connected component per stop, ignoring time
	stopIdx    map[string]int32

	mu          sync.Mutex
	activeCache map[Day][]bool // per date: is trip i running that day
}

// NumTrips returns the number of trips in the network.
func (n *Network) NumTrips() int { return len(n.trips) }

// NumConnections returns the number of elementary connections.
func (n *Network) NumConnections() int { return len(n.conns) }

// activeTrips returns, for date d, whether each trip runs that day.
func (n *Network) activeTrips(d Day) []bool {
	n.mu.Lock()
	defer n.mu.Unlock()
	if act, ok := n.activeCache[d]; ok {
		return act
	}
	wd := Weekday(d)
	svcOn := make([]bool, len(n.services))
	for i := range n.services {
		svcOn[i] = n.services[i].runsOn(int32(i), d, wd, n.exceptions)
	}
	act := make([]bool, len(n.trips))
	for t := range n.trips {
		act[t] = svcOn[n.trips[t].Service]
	}
	if len(n.activeCache) >= 16 {
		n.activeCache = map[Day][]bool{}
	}
	n.activeCache[d] = act
	return act
}

// ResolveStop maps a stop ID, or a stop name (case-insensitive), to a stop index.
// It fails with a helpful message when nothing or several stops match.
func (n *Network) ResolveStop(query string) (int32, error) {
	q := strings.TrimSpace(query)
	if q == "" {
		return -1, fmt.Errorf("empty stop name")
	}
	if i, ok := n.stopIdx[q]; ok {
		if !n.used[i] {
			return -1, fmt.Errorf("stop %q exists but no bus serves it", q)
		}
		return i, nil
	}
	lq := strings.ToLower(q)
	var exact, partial []int32
	for i := range n.Stops {
		if !n.used[i] {
			continue
		}
		name := strings.ToLower(n.Stops[i].Name)
		switch {
		case name == lq:
			exact = append(exact, int32(i))
		case strings.Contains(name, lq):
			partial = append(partial, int32(i))
		}
	}
	m := exact
	if len(m) == 0 {
		m = partial
	}
	switch len(m) {
	case 0:
		return -1, fmt.Errorf("no bus stop matches %q (use -find to search)", q)
	case 1:
		return m[0], nil
	}
	var b strings.Builder
	for i, s := range m {
		if i == 10 {
			b.WriteString(", ...")
			break
		}
		if i > 0 {
			b.WriteString(", ")
		}
		fmt.Fprintf(&b, "%q (id %s)", n.Stops[s].Name, n.Stops[s].ID)
	}
	return -1, fmt.Errorf("%q is ambiguous, it matches %d stops: %s. Use a stop id", q, len(m), b.String())
}

// FindStops returns the served stops whose name contains text (or whose id equals it).
func (n *Network) FindStops(text string) []int32 {
	lq := strings.ToLower(strings.TrimSpace(text))
	var out []int32
	for i := range n.Stops {
		if !n.used[i] {
			continue
		}
		if n.Stops[i].ID == strings.TrimSpace(text) || strings.Contains(strings.ToLower(n.Stops[i].Name), lq) {
			out = append(out, int32(i))
		}
	}
	return out
}

// DayOf returns the Day of the calendar date of t.
func DayOf(t time.Time) Day {
	y, m, d := t.Date()
	return Day(time.Date(y, m, d, 0, 0, 0, 0, time.UTC).Unix() / secondsPerDay)
}

// Today returns the local calendar date.
func Today() Day { return DayOf(time.Now()) }

// ParseDate accepts YYYY-MM-DD or YYYYMMDD.
func ParseDate(s string) (Day, error) {
	s = strings.TrimSpace(s)
	for _, layout := range []string{"2006-01-02", "20060102"} {
		if t, err := time.Parse(layout, s); err == nil {
			return DayOf(t), nil
		}
	}
	return 0, fmt.Errorf("bad date %q: use YYYY-MM-DD", s)
}

// Weekday returns the day of the week, Sunday = 0. 1970-01-01 was a Thursday.
func Weekday(d Day) int {
	return int(((int64(d)+4)%7 + 7) % 7)
}

// DayString formats a Day such as "Tue 2026-12-01".
func DayString(d Day) string {
	return time.Unix(int64(d)*secondsPerDay, 0).UTC().Format("Mon 2006-01-02")
}

// ParseClock parses HH:MM or HH:MM:SS. Hours may exceed 23 (for trips past midnight).
func ParseClock(s string) (int32, error) {
	parts := strings.Split(strings.TrimSpace(s), ":")
	if len(parts) < 2 || len(parts) > 3 {
		return 0, fmt.Errorf("bad time %q: use HH:MM or HH:MM:SS", s)
	}
	var v [3]int
	for i, p := range parts {
		x, err := strconv.Atoi(p)
		if err != nil || x < 0 {
			return 0, fmt.Errorf("bad time %q: use HH:MM or HH:MM:SS", s)
		}
		v[i] = x
	}
	if v[1] > 59 || v[2] > 59 {
		return 0, fmt.Errorf("bad time %q: minutes and seconds must be below 60", s)
	}
	return int32(v[0]*3600 + v[1]*60 + v[2]), nil
}

// Clock formats seconds after midnight as HH:MM, adding "(+N day)" past midnight.
func Clock(sec int32) string {
	days := sec / secondsPerDay
	rem := sec % secondsPerDay
	s := fmt.Sprintf("%02d:%02d", rem/3600, rem%3600/60)
	if days > 0 {
		s += fmt.Sprintf(" (+%d day)", days)
	}
	return s
}
