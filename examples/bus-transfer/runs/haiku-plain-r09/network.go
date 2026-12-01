package busplan

import (
	"cmp"
	"errors"
	"fmt"
	"slices"
	"sort"
	"strings"
	"sync"
	"time"
)

// defaultTransferSeconds is the minimum time to change buses when the query
// does not say otherwise.
const defaultTransferSeconds = 3 * 60

// Network is a loaded timetable, ready for journey queries. It is safe for
// concurrent use.
type Network struct {
	f          *feed
	stopByName map[string][]int32 // lower-cased stop name -> stops with that name
	sameStop   []int32            // per stop: minimum change time from transfers.txt (type 2)
	foot       [][]footpath       // per stop: walking transfers to other stops

	mu  sync.Mutex
	day *dayIndex // connections for the most recently queried service day
}

type footpath struct {
	to, dur int32
}

// connection is one ride between two consecutive stops of a trip run.
type connection struct {
	dep, arr int32
	from, to int32
	inst     int32 // index into dayIndex.insts
	pos      int32 // position of from in the trip's stop sequence
}

// instance is one run of a trip on one service day.
type instance struct {
	trip   int32
	offset int32 // added to the timetable: 0 for this day's run, -86400 for yesterday's run
}

// dayIndex holds every connection that can be ridden on one service date,
// sorted by departure time. Connection scanning works on this slice directly.
type dayIndex struct {
	date  int
	conns []connection
	insts []instance
}

// Load reads a GTFS feed from a directory or a .zip file.
func Load(src string) (*Network, error) {
	open, closeFn, err := openFeed(src)
	if err != nil {
		return nil, err
	}
	defer closeFn()
	f, err := parseFeed(open)
	if err != nil {
		return nil, err
	}
	return newNetwork(f), nil
}

func newNetwork(f *feed) *Network {
	n := &Network{
		f:          f,
		stopByName: make(map[string][]int32, len(f.stopNames)),
		sameStop:   make([]int32, len(f.stopIDs)),
		foot:       make([][]footpath, len(f.stopIDs)),
	}
	for i, name := range f.stopNames {
		k := strings.ToLower(name)
		n.stopByName[k] = append(n.stopByName[k], int32(i))
	}
	for _, t := range f.transfers {
		switch {
		case t.kind == 3: // transfer not possible
		case t.from == t.to:
			if t.kind == 2 && t.minTime > n.sameStop[t.from] {
				n.sameStop[t.from] = t.minTime
			}
		default:
			n.foot[t.from] = append(n.foot[t.from], footpath{to: t.to, dur: t.minTime})
		}
	}
	return n
}

// NumStops returns the number of stops in the feed.
func (n *Network) NumStops() int { return len(n.f.stopIDs) }

// NumTrips returns the number of trips in the feed.
func (n *Network) NumTrips() int { return len(n.f.trips) }

// Query asks for the journey that arrives earliest.
type Query struct {
	From, To string        // stop_id or stop name (names match all stops with that name)
	Date     string        // YYYY-MM-DD or YYYYMMDD; empty means today
	Depart   string        // HH:MM or HH:MM:SS, not before this time; empty means now
	Transfer time.Duration // minimum time to change buses; zero means 3 minutes
}

// NoJourneyError reports that the query is valid but no journey exists.
type NoJourneyError struct {
	Message string
}

func (e *NoJourneyError) Error() string { return e.Message }

// Plan returns the journey that reaches the destination earliest, departing
// the origin no earlier than the requested time. If there is none, it returns
// a *NoJourneyError that explains why.
func (n *Network) Plan(q Query) (*Journey, error) {
	if q.Transfer < 0 {
		return nil, errors.New("transfer time cannot be negative")
	}
	date, err := resolveDate(q.Date)
	if err != nil {
		return nil, err
	}
	t0, err := resolveDepart(q.Depart)
	if err != nil {
		return nil, err
	}
	buf := int32(defaultTransferSeconds)
	if q.Transfer > 0 {
		buf = int32(q.Transfer / time.Second)
	}
	from, err := n.resolveStop(q.From)
	if err != nil {
		return nil, fmt.Errorf("origin: %w", err)
	}
	to, err := n.resolveStop(q.To)
	if err != nil {
		return nil, fmt.Errorf("destination: %w", err)
	}

	day := n.dayFor(date)
	s := newSearch(n, day, buf)
	if lab := s.run(from, to, t0); lab >= 0 {
		j := n.journey(s, lab, date, t0)
		j.From, j.To = q.From, q.To
		return j, nil
	}

	// Nothing after the requested time. Find out whether the stops are
	// linked at all on this day, and if so when the first journey leaves.
	s0 := newSearch(n, day, buf)
	if lab := s0.run(from, to, 0); lab >= 0 {
		first := n.journey(s0, lab, date, 0)
		first.From, first.To = q.From, q.To
		return nil, &NoJourneyError{Message: fmt.Sprintf(
			"no journey from %s to %s departing at or after %s on %s. "+
				"The earliest journey that day leaves at %s and arrives at %s.",
			q.From, q.To, formatClock(t0), formatDate(date), first.DepartTime, first.ArriveTime)}
	}
	return nil, &NoJourneyError{Message: fmt.Sprintf(
		"no journey from %s to %s on %s: no bus services link these stops that day, "+
			"even with unlimited waiting. Only services running on that date are considered.",
		q.From, q.To, formatDate(date))}
}

// dayFor returns the connection index for a service date, building it on
// first use and caching the most recent date.
func (n *Network) dayFor(date int) *dayIndex {
	n.mu.Lock()
	defer n.mu.Unlock()
	if n.day == nil || n.day.date != date {
		n.day = n.buildDay(date)
	}
	return n.day
}

// buildDay expands the timetable for one service date. Trips running today
// are included with their own times. Trips running yesterday are included
// shifted back by a day, so that after-midnight runs (times of 24:00 or more)
// are found too. Connections are sorted by departure time.
func (n *Network) buildDay(date int) *dayIndex {
	f := n.f
	today := f.activeOn(date)
	yesterday := f.activeOn(addDays(date, -1))
	d := &dayIndex{date: date}

	type run struct {
		active bool
		offset int32
	}
	for t := range f.trips {
		st := f.stopTimes[f.tripStart[t]:f.tripStart[t+1]]
		if len(st) < 2 {
			continue
		}
		svc := f.trips[t].svc
		for _, r := range [2]run{{today[svc], 0}, {yesterday[svc], -secondsPerDay}} {
			if !r.active {
				continue
			}
			inst := int32(len(d.insts))
			d.insts = append(d.insts, instance{trip: int32(t), offset: r.offset})
			for p := 0; p+1 < len(st); p++ {
				dep := st[p].dep + r.offset
				if dep < 0 {
					continue // left before this service day began
				}
				arr := st[p+1].arr + r.offset
				if arr < dep {
					arr = dep
				}
				d.conns = append(d.conns, connection{
					dep: dep, arr: arr,
					from: st[p].stop, to: st[p+1].stop,
					inst: inst, pos: int32(p),
				})
			}
		}
	}
	slices.SortFunc(d.conns, func(a, b connection) int { return cmp.Compare(a.dep, b.dep) })
	return d
}

// resolveStop finds the stops named by a user query: an exact stop_id first,
// then an exact stop name (case-insensitive). Unknown names get suggestions.
func (n *Network) resolveStop(q string) ([]int32, error) {
	q = strings.TrimSpace(q)
	if q == "" {
		return nil, errors.New("no stop given")
	}
	if i, ok := n.f.stopIndex[q]; ok {
		return []int32{i}, nil
	}
	lq := strings.ToLower(q)
	if ids := n.stopByName[lq]; len(ids) > 0 {
		return ids, nil
	}
	var names []string
	for name := range n.stopByName {
		if strings.Contains(name, lq) {
			names = append(names, name)
		}
	}
	sort.Strings(names)
	msg := fmt.Sprintf("no stop matches %q", q)
	if len(names) > 0 {
		if len(names) > 5 {
			names = names[:5]
		}
		shown := make([]string, len(names))
		for i, name := range names {
			shown[i] = n.f.stopNames[n.stopByName[name][0]]
		}
		msg += "; did you mean: " + strings.Join(shown, ", ")
	}
	return nil, errors.New(msg)
}

func resolveDate(s string) (int, error) {
	if s == "" {
		return dateInt(time.Now()), nil
	}
	return parseDate(s)
}

func resolveDepart(s string) (int32, error) {
	if s == "" {
		now := time.Now()
		return int32(now.Hour()*3600 + now.Minute()*60 + now.Second()), nil
	}
	return parseClock(s)
}
