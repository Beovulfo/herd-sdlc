// Package router finds the earliest-arrival journey between two stops using
// the Connection Scan Algorithm (Dibbelt, Pajor, Strasser, Wagner, 2013).
//
// The scan walks every bus departure (a "connection": one bus driving from
// one stop to the next) in departure-time order, once. It keeps, per stop,
// the earliest arrival found so far, and per bus run, whether a passenger is
// on it. There is no preprocessing, so the planner works on any feed as
// loaded, and the cost of a query grows with the number of departures in
// the search window, not with the square of the number of stops.
//
// Changing buses at a stop requires Options.MinChange seconds between the
// arrival and the next departure. Staying on the same bus never needs
// that margin, and neither does the first bus taken from the origin.
package router

import (
	"cmp"
	"errors"
	"fmt"
	"math"
	"slices"
	"sort"
	"strings"
	"sync"

	"busplanner/gtfs"
)

const daySeconds = 86400

const (
	unset     = math.MaxInt64 // no arrival time known yet
	unreached = -2            // stop not reached yet (arrRide value)
	origin    = -1            // stop is the start (arrRide value)
)

// Options controls a query.
type Options struct {
	// MinChange is the minimum time in seconds between getting off one bus
	// and getting on the next one at the same stop.
	MinChange int64
	// MaxTravel bounds the search: no journey arriving later than
	// departure+MaxTravel is considered.
	MaxTravel int64
}

// DefaultOptions uses a 3 minute change time and a 24 hour search window.
var DefaultOptions = Options{MinChange: 180, MaxTravel: daySeconds}

// Leg is one ride on one bus run, from boarding to getting off.
type Leg struct {
	Trip int32 // index into Feed.Trips
	From int32 // stop where the bus is boarded
	To   int32 // stop where the bus is left
	Dep  int64 // boarding time (seconds since Unix epoch, as a service-time scale)
	Arr  int64 // time of getting off
}

// Journey is the earliest-arrival answer to a query.
type Journey struct {
	Origin      int32
	Destination int32
	Depart      int64 // query departure time
	Arrive      int64 // earliest arrival at the destination
	Legs        []Leg
}

// NoJourneyError is returned when the destination cannot be reached. Reason
// explains what was found, in plain words.
type NoJourneyError struct {
	Reason string
}

func (e *NoJourneyError) Error() string { return e.Reason }

// conn is one bus hop: a bus departs From at Dep and arrives To at Arr.
// Dep and Arr are seconds since midnight of the connection's service day.
type conn struct {
	dep, arr int32
	from, to int32
	trip     int32
}

// ride is a boarding of a bus run.
type ride struct {
	trip    int32
	from    int32
	dep     int64
	prev    int32 // ride that brought the passenger to From, or origin
	prevArr int64 // arrival time at From via prev
}

// Planner answers journey queries over one feed. Connections for each
// service day are built on first use and cached. Only days inside recent
// query windows are kept, so memory stays bounded when many dates are
// queried. Plan is safe for concurrent use.
type Planner struct {
	feed *gtfs.Feed
	mu   sync.Mutex
	days map[int64][]conn
}

// New creates a planner for a feed.
func New(feed *gtfs.Feed) *Planner {
	return &Planner{feed: feed, days: make(map[int64][]conn)}
}

// Feed returns the feed the planner works on.
func (p *Planner) Feed() *gtfs.Feed { return p.feed }

func floorDiv(a, b int64) int64 {
	q := a / b
	if a%b != 0 && (a < 0) != (b < 0) {
		q--
	}
	return q
}

// Plan returns the earliest-arrival journey from origin to dest for a
// passenger at origin at time depart. Times are seconds on the same scale
// as Journey.Depart: day*86400 + seconds into that day, where day comes
// from gtfs.DayFromDate.
//
// If no journey exists, the error is a *NoJourneyError that says why.
func (p *Planner) Plan(origin32, dest32 int32, depart int64, opt Options) (*Journey, error) {
	f := p.feed
	if opt.MinChange < 0 {
		return nil, errors.New("minimum change time must not be negative")
	}
	if opt.MaxTravel <= 0 {
		return nil, errors.New("maximum travel time must be positive")
	}
	if origin32 < 0 || int(origin32) >= len(f.Stops) || dest32 < 0 || int(dest32) >= len(f.Stops) {
		return nil, errors.New("unknown stop")
	}
	if origin32 == dest32 {
		return nil, errors.New("origin and destination are the same stop")
	}

	horizon := depart + opt.MaxTravel
	first := floorDiv(depart, daySeconds) - 1 // trips from the previous service day can run past midnight
	last := floorDiv(horizon, daySeconds)
	W := int(last - first + 1)
	days := p.dayConns(first, last)

	// Each day's connections are sorted by time of day. Start each day at
	// the first departure not before the query time.
	pos := make([]int, W)
	for w := 0; w < W; w++ {
		rel := depart - (first+int64(w))*daySeconds
		c := days[w]
		pos[w] = sort.Search(len(c), func(i int) bool { return int64(c[i].dep) >= rel })
	}

	arrTime := make([]int64, len(f.Stops))
	arrRide := make([]int32, len(f.Stops))
	for i := range arrRide {
		arrRide[i] = unreached
		arrTime[i] = unset
	}
	arrTime[origin32] = depart
	arrRide[origin32] = origin

	// onRide[trip*W + w] is 1 + index in rides for the run of that trip on
	// service day first+w, or 0 if no passenger has boarded it.
	onRide := make([]int32, len(f.Trips)*W)
	var rides []ride
	seenOrigin, seenDest := false, false

	for {
		// Pick the next departure in time order across the day streams.
		best := -1
		var bestAbs int64
		for w := 0; w < W; w++ {
			if pos[w] < len(days[w]) {
				abs := (first+int64(w))*daySeconds + int64(days[w][pos[w]].dep)
				if best < 0 || abs < bestAbs {
					best, bestAbs = w, abs
				}
			}
		}
		if best < 0 || bestAbs > horizon {
			break
		}
		// Nothing departing at or after the best known arrival can improve it.
		if arrTime[dest32] != unset && bestAbs >= arrTime[dest32] {
			break
		}

		c := days[best][pos[best]]
		pos[best]++
		if c.from == origin32 {
			seenOrigin = true
		}
		if c.to == dest32 {
			seenDest = true
		}

		inst := int(c.trip)*W + best
		r := onRide[inst] - 1
		if r < 0 && arrRide[c.from] != unreached {
			buf := opt.MinChange
			if arrRide[c.from] == origin {
				buf = 0
			}
			if bestAbs >= arrTime[c.from]+buf {
				rides = append(rides, ride{trip: c.trip, from: c.from, dep: bestAbs, prev: arrRide[c.from], prevArr: arrTime[c.from]})
				r = int32(len(rides) - 1)
				onRide[inst] = r + 1
			}
		}
		if r >= 0 {
			arrAbs := (first+int64(best))*daySeconds + int64(c.arr)
			if arrAbs < arrTime[c.to] {
				arrTime[c.to] = arrAbs
				arrRide[c.to] = r
			}
		}
	}

	// A bus may leave inside the window and still arrive after it.
	if arrTime[dest32] == unset || arrTime[dest32] > horizon {
		return nil, p.noJourney(origin32, dest32, depart, opt, seenOrigin, seenDest)
	}

	// Walk back from the destination through the rides.
	var legs []Leg
	cur, curArr, r := dest32, arrTime[dest32], arrRide[dest32]
	for r >= 0 {
		R := rides[r]
		legs = append(legs, Leg{Trip: R.trip, From: R.from, To: cur, Dep: R.dep, Arr: curArr})
		cur, curArr, r = R.from, R.prevArr, R.prev
	}
	slices.Reverse(legs)
	return &Journey{Origin: origin32, Destination: dest32, Depart: depart, Arrive: arrTime[dest32], Legs: legs}, nil
}

func (p *Planner) noJourney(o, d int32, depart int64, opt Options, seenOrigin, seenDest bool) error {
	f := p.feed
	window := humanSeconds(opt.MaxTravel)
	ref := floorDiv(depart, daySeconds)
	var reason string
	switch {
	case !seenOrigin:
		reason = fmt.Sprintf("no journey from %s to %s: no bus leaves %s at or after %s within the next %s",
			f.Stops[o].Name, f.Stops[d].Name, f.Stops[o].Name, FormatTime(depart, ref), window)
	case !seenDest:
		reason = fmt.Sprintf("no journey from %s to %s: no bus reaches %s within the next %s",
			f.Stops[o].Name, f.Stops[d].Name, f.Stops[d].Name, window)
	default:
		reason = fmt.Sprintf("no journey from %s to %s departing %s: buses run between them, but no chain of buses gets there within the next %s with at least %s between buses",
			f.Stops[o].Name, f.Stops[d].Name, FormatTime(depart, ref), window, humanSeconds(opt.MinChange))
	}
	return &NoJourneyError{Reason: reason}
}

// humanSeconds writes a duration such as "24 hours", "1 hour 30 minutes" or "3 minutes".
func humanSeconds(sec int64) string {
	h, m := sec/3600, sec%3600/60
	var parts []string
	if h > 0 {
		parts = append(parts, plural(h, "hour"))
	}
	if m > 0 || h == 0 {
		parts = append(parts, plural(m, "minute"))
	}
	return strings.Join(parts, " ")
}

func plural(n int64, unit string) string {
	if n == 1 {
		return "1 " + unit
	}
	return fmt.Sprintf("%d %ss", n, unit)
}

// dayConns returns the sorted connections for each service day first..last,
// building any that are not cached. Cached days outside the range are dropped.
func (p *Planner) dayConns(first, last int64) [][]conn {
	p.mu.Lock()
	defer p.mu.Unlock()
	for d := range p.days {
		if d < first || d > last {
			delete(p.days, d)
		}
	}
	out := make([][]conn, 0, last-first+1)
	for d := first; d <= last; d++ {
		c, ok := p.days[d]
		if !ok {
			c = p.build(d)
			p.days[d] = c
		}
		out = append(out, c)
	}
	return out
}

// build lists every bus hop that runs on service day `day`, sorted by departure time.
func (p *Planner) build(day int64) []conn {
	f := p.feed
	active := f.ActiveServices(gtfs.DateFromDay(day))
	n := 0
	for ti := range f.Trips {
		if t := &f.Trips[ti]; active[t.Service] && len(t.Stops) > 1 {
			n += len(t.Stops) - 1
		}
	}
	out := make([]conn, 0, n)
	for ti := range f.Trips {
		t := &f.Trips[ti]
		if !active[t.Service] {
			continue
		}
		for i := 0; i+1 < len(t.Stops); i++ {
			out = append(out, conn{dep: t.Dep[i], arr: t.Arr[i+1], from: t.Stops[i], to: t.Stops[i+1], trip: int32(ti)})
		}
	}
	slices.SortFunc(out, func(a, b conn) int { return cmp.Compare(a.dep, b.dep) })
	return out
}

// FormatTime shows t as HH:MM, adding "(+N)" when it falls N days after ref.
func FormatTime(t int64, ref int64) string {
	day := floorDiv(t, daySeconds)
	s := t - day*daySeconds
	out := fmt.Sprintf("%02d:%02d", s/3600, s%3600/60)
	if day > ref {
		out += fmt.Sprintf(" (+%d)", day-ref)
	}
	return out
}
