// Package planner finds the earliest-arrival journey between two sets of
// stops using the Connection Scan Algorithm (Dibbelt, Pajor, Strasser,
// Wagner, 2013) over the per-day connection lists of package timetable.
//
// Rules:
//   - You may board a vehicle at or after the requested departure time.
//   - Changing vehicles needs at least MinChange between getting off one
//     vehicle and boarding the next. Staying on the same vehicle needs nothing.
//   - Boarding at an origin stop needs no change time, because you start there.
package planner

import (
	"errors"
	"fmt"
	"math"
	"sort"
	"strings"
	"time"

	"busplanner/internal/gtfs"
	"busplanner/internal/timetable"
)

var (
	// ErrNoJourney is wrapped by every error that means no journey exists.
	ErrNoJourney = errors.New("no journey")
	// ErrSameStop is returned when the origin and destination are the same stop.
	ErrSameStop = errors.New("origin and destination are the same stop")
)

// Request is a journey query. All times are Unix seconds.
type Request struct {
	From, To  []int32 // stop indices; journeys may start at any From and end at any To
	Depart    int64   // earliest departure
	MinChange int64   // seconds needed between getting off one vehicle and boarding another
	Horizon   int64   // journeys must depart within [Depart, Depart+Horizon]
}

// Leg is one ride on one vehicle.
type Leg struct {
	Trip     int32 // feed trip index
	From, To int32 // stop indices
	Dep, Arr int64 // Unix seconds
}

// Journey is an earliest-arrival journey: the legs in travel order.
type Journey struct {
	Legs   []Leg
	Depart int64 // departure of the first leg
	Arrive int64 // arrival of the last leg
}

// label records how a stop was reached: the leg that ended there. Labels are
// immutable and linked backwards, so a journey can be rebuilt from its last leg.
type label struct {
	trip     int32
	from, to int32
	dep, arr int64
	prev     *label
}

// boarding records a vehicle run that the search has got on.
type boarding struct {
	prev *label // how the boarding stop was reached (nil at an origin)
	from int32
	dep  int64
	trip int32
}

type scanResult struct {
	best       *label // arrival label at the best destination, or nil
	arr        int64  // its arrival time
	departures int    // connections leaving an origin inside the window
}

// Plan returns the journey with the earliest arrival at any destination.
// When there is none, the error wraps ErrNoJourney and says why.
func Plan(ix *timetable.Index, req Request) (*Journey, error) {
	if len(req.From) == 0 || len(req.To) == 0 {
		return nil, errors.New("origin and destination are required")
	}
	if req.MinChange < 0 {
		return nil, errors.New("minimum change time cannot be negative")
	}
	if req.Horizon <= 0 {
		return nil, errors.New("search window must be positive")
	}
	for _, a := range req.From {
		for _, b := range req.To {
			if a == b {
				return nil, ErrSameStop
			}
		}
	}

	res := scan(ix, req, req.MinChange)
	if res.best == nil {
		return nil, explain(ix, req, res.departures)
	}

	var chain []*label
	for l := res.best; l != nil; l = l.prev {
		chain = append(chain, l)
	}
	j := &Journey{Legs: make([]Leg, len(chain))}
	for i := range chain {
		l := chain[len(chain)-1-i]
		j.Legs[i] = Leg{Trip: l.trip, From: l.from, To: l.to, Dep: l.dep, Arr: l.arr}
	}
	j.Depart = j.Legs[0].Dep
	j.Arrive = j.Legs[len(j.Legs)-1].Arr
	return j, nil
}

// scan runs the Connection Scan over the service days that overlap the
// search window, in departure-time order.
func scan(ix *timetable.Index, req Request, minChange int64) scanResult {
	const inf = math.MaxInt64
	n := ix.Feed.NumStops()
	arr := make([]int64, n) // earliest arrival per stop
	labelAt := make([]*label, n)
	origin := make([]bool, n)
	target := make([]bool, n)
	for i := range arr {
		arr[i] = inf
	}
	for _, s := range req.From {
		arr[s] = req.Depart
		origin[s] = true
	}
	for _, s := range req.To {
		target[s] = true
	}

	end := req.Depart + req.Horizon
	days := ix.DaysBetween(req.Depart, end)
	cur := make([]int, len(days))
	for k, d := range days {
		want := req.Depart - d.Base
		cur[k] = sort.Search(len(d.Conns), func(i int) bool { return int64(d.Conns[i].Dep) >= want })
	}

	boardings := make(map[int64]*boarding)
	res := scanResult{arr: inf}
	for {
		// Next connection in time order across the day lists.
		next := -1
		var nextDep int64
		for k, d := range days {
			if cur[k] < len(d.Conns) {
				t := d.Base + int64(d.Conns[cur[k]].Dep)
				if next < 0 || t < nextDep {
					next, nextDep = k, t
				}
			}
		}
		// Nothing later can improve the best arrival once departures reach it.
		if next < 0 || nextDep > end || nextDep >= res.arr {
			break
		}
		d := days[next]
		c := d.Conns[cur[next]]
		cur[next]++
		if origin[c.From] {
			res.departures++
		}

		key := int64(next)<<32 | int64(c.Run)
		b := boardings[key]
		if b == nil {
			// Not yet on this vehicle: board here if we can make it.
			if arr[c.From] == inf {
				continue
			}
			var buffer int64
			if !origin[c.From] {
				buffer = minChange
			}
			if arr[c.From]+buffer > nextDep {
				continue
			}
			b = &boarding{prev: labelAt[c.From], from: c.From, dep: nextDep, trip: d.RunTrip[c.Run]}
			boardings[key] = b
		}

		at := d.Base + int64(c.Arr)
		if at < arr[c.To] {
			arr[c.To] = at
			l := &label{trip: b.trip, from: b.from, to: c.To, dep: b.dep, arr: at, prev: b.prev}
			labelAt[c.To] = l
			if target[c.To] && at < res.arr {
				res.arr, res.best = at, l
			}
		}
	}
	return res
}

// explain says why no journey was found, in terms the traveller can act on.
func explain(ix *timetable.Index, req Request, departures int) error {
	from, to := stopNames(ix, req.From), stopNames(ix, req.To)
	if !ix.Linked(req.From, req.To) {
		return fmt.Errorf("%w: no bus line links %s and %s; they lie in separate parts of the network",
			ErrNoJourney, from, to)
	}
	if req.MinChange > 0 {
		if alt := scan(ix, req, 0); alt.best != nil {
			return fmt.Errorf("%w: %s and %s are connected, but only by changes that take less than %d min; "+
				"with no minimum change time the earliest arrival would be %s",
				ErrNoJourney, from, to, req.MinChange/60, timeLabel(ix, req.Depart, alt.arr))
		}
	}
	end := req.Depart + req.Horizon
	if departures == 0 {
		return fmt.Errorf("%w: no bus leaves %s between %s and %s",
			ErrNoJourney, from, timeLabel(ix, req.Depart, req.Depart), timeLabel(ix, req.Depart, end))
	}
	return fmt.Errorf("%w: buses leave %s, but none reaches %s before the search window ends at %s",
		ErrNoJourney, from, to, timeLabel(ix, req.Depart, end))
}

// timeLabel formats t as HH:MM in the feed's time zone, with the weekday
// added when t falls on a different date from ref.
func timeLabel(ix *timetable.Index, ref, t int64) string {
	loc := ix.Feed.Location
	tt := time.Unix(t, 0).In(loc)
	if gtfs.DateOf(tt) != gtfs.DateOf(time.Unix(ref, 0).In(loc)) {
		return tt.Format("Mon 15:04")
	}
	return tt.Format("15:04")
}

func stopNames(ix *timetable.Index, stops []int32) string {
	var names []string
	seen := map[string]bool{}
	for _, s := range stops {
		n := ix.Feed.StopNames[s]
		if !seen[n] {
			seen[n] = true
			names = append(names, fmt.Sprintf("%q", n))
		}
	}
	return strings.Join(names, " / ")
}
