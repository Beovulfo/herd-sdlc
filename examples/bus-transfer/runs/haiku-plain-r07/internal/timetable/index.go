// Package timetable turns a loaded GTFS feed into per-service-day lists of
// elementary connections (one vehicle hop between two consecutive stops),
// which is the input of the journey search.
package timetable

import (
	"errors"
	"fmt"
	"sort"
	"strings"
	"sync"
	"time"

	"busplanner/internal/gtfs"
)

// Conn is one vehicle hop from stop From to stop To.
type Conn struct {
	From, To int32 // stop indices
	Dep, Arr int32 // seconds after the service-day start
	Run      int32 // index into Day.RunTrip
}

// Day holds every connection that operates on one service date, sorted by departure.
type Day struct {
	Date    int32
	Base    int64   // Unix time at which the service day starts
	Conns   []Conn  // sorted by Dep
	RunTrip []int32 // feed trip index of each run (one run per vehicle trip)
}

// Index is a feed prepared for searching. Day lists are built lazily per date
// and cached.
type Index struct {
	Feed *gtfs.Feed

	used   []bool  // stop is served by at least one trip
	parent []int32 // union-find over stops: same component = connected by service
	byName map[string][]int32

	mu   sync.Mutex
	days map[int32]*Day
}

// NewIndex prepares a feed for searching.
func NewIndex(f *gtfs.Feed) *Index {
	n := f.NumStops()
	ix := &Index{
		Feed:   f,
		used:   make([]bool, n),
		parent: make([]int32, n),
		byName: map[string][]int32{},
		days:   map[int32]*Day{},
	}
	for i := range ix.parent {
		ix.parent[i] = int32(i)
	}
	for _, t := range f.Trips {
		for k := t.First; k < t.First+t.N; k++ {
			ix.used[f.StopSeq[k]] = true
		}
		for k := t.First; k+1 < t.First+t.N; k++ {
			ix.union(f.StopSeq[k], f.StopSeq[k+1])
		}
	}
	for i := 0; i < n; i++ {
		if ix.used[i] {
			key := normalize(f.StopNames[i])
			ix.byName[key] = append(ix.byName[key], int32(i))
		}
	}
	return ix
}

// Day returns the connections operating on the given service date.
func (ix *Index) Day(date int32) *Day {
	ix.mu.Lock()
	defer ix.mu.Unlock()
	if d, ok := ix.days[date]; ok {
		return d
	}
	d := ix.build(date)
	ix.days[date] = d
	return d
}

// DaysBetween returns the service days that can contribute to journeys
// departing in [from, to] (Unix seconds). It includes the day before the
// first date, because trips past midnight belong to the previous service day.
func (ix *Index) DaysBetween(from, to int64) []*Day {
	loc := ix.Feed.Location
	first := gtfs.AddDays(gtfs.DateOf(time.Unix(from, 0).In(loc)), -1, loc)
	last := gtfs.DateOf(time.Unix(to, 0).In(loc))
	var out []*Day
	for d := first; d <= last; d = gtfs.AddDays(d, 1, loc) {
		out = append(out, ix.Day(d))
	}
	return out
}

func (ix *Index) build(date int32) *Day {
	f := ix.Feed
	active := make([]bool, len(f.Services))
	for i := range f.Services {
		active[i] = f.Services[i].RunsOn(date)
	}
	d := &Day{Date: date, Base: gtfs.ServiceDayStart(date, f.Location)}
	for ti := range f.Trips {
		trip := &f.Trips[ti]
		if trip.N < 2 || !active[trip.Service] {
			continue
		}
		if freqs := f.Frequencies[int32(ti)]; len(freqs) > 0 {
			template := f.Dep[trip.First]
			for _, fr := range freqs {
				for t := fr.Start; t < fr.End; t += fr.Headway {
					ix.addRun(d, int32(ti), t-template)
				}
			}
		} else {
			ix.addRun(d, int32(ti), 0)
		}
	}
	sortByDep(d.Conns)
	return d
}

// addRun adds one vehicle run of trip ti, with all its times shifted by shift.
func (ix *Index) addRun(d *Day, ti int32, shift int32) {
	f := ix.Feed
	t := f.Trips[ti]
	run := int32(len(d.RunTrip))
	d.RunTrip = append(d.RunTrip, ti)
	for k := t.First; k+1 < t.First+t.N; k++ {
		d.Conns = append(d.Conns, Conn{
			From: f.StopSeq[k],
			To:   f.StopSeq[k+1],
			Dep:  f.Dep[k] + shift,
			Arr:  f.Arr[k+1] + shift,
			Run:  run,
		})
	}
}

// sortByDep sorts connections by departure with a stable two-pass radix sort.
func sortByDep(c []Conn) {
	tmp := make([]Conn, len(c))
	counts := make([]int, 1<<16+1)
	key := func(x Conn) uint32 { return uint32(x.Dep) ^ 0x80000000 }
	for _, shift := range []uint{0, 16} {
		for i := range counts {
			counts[i] = 0
		}
		for _, x := range c {
			counts[((key(x)>>shift)&0xFFFF)+1]++
		}
		for i := 1; i < len(counts); i++ {
			counts[i] += counts[i-1]
		}
		for _, x := range c {
			k := (key(x) >> shift) & 0xFFFF
			tmp[counts[k]] = x
			counts[k]++
		}
		c, tmp = tmp, c
	}
	// Two passes: the sorted result is back in the original slice.
}

func (ix *Index) find(x int32) int32 {
	for ix.parent[x] != x {
		ix.parent[x] = ix.parent[ix.parent[x]]
		x = ix.parent[x]
	}
	return x
}

func (ix *Index) union(a, b int32) {
	if ra, rb := ix.find(a), ix.find(b); ra != rb {
		ix.parent[ra] = rb
	}
}

// Linked reports whether some stop in a and some stop in b lie in the same
// connected part of the network. If not, no journey can join them at any time.
func (ix *Index) Linked(a, b []int32) bool {
	for _, x := range a {
		rx := ix.find(x)
		for _, y := range b {
			if rx == ix.find(y) {
				return true
			}
		}
	}
	return false
}

// Resolve maps a user-supplied stop to the stop indices it denotes: a stop_id,
// or all served stops with that name (case-insensitive). Several stops may
// share a name, e.g. the two platforms of one bus stop.
func (ix *Index) Resolve(q string) ([]int32, error) {
	q = strings.TrimSpace(q)
	if i, ok := ix.Feed.StopIndex[q]; ok && ix.used[i] {
		return []int32{i}, nil
	}
	if s := ix.byName[normalize(q)]; len(s) > 0 {
		return s, nil
	}
	msg := fmt.Sprintf("no served stop matches %q", q)
	if hints := ix.Search(q, 5); len(hints) > 0 {
		var names []string
		seen := map[string]bool{}
		for _, s := range hints {
			if n := ix.Feed.StopNames[s]; !seen[n] {
				seen[n] = true
				names = append(names, n)
			}
		}
		msg += "; did you mean: " + strings.Join(names, ", ")
	}
	return nil, errors.New(msg)
}

// Search returns up to limit served stops whose name contains text
// (case-insensitive), ordered by name.
func (ix *Index) Search(text string, limit int) []int32 {
	key := normalize(text)
	var keys []string
	for k := range ix.byName {
		if strings.Contains(k, key) {
			keys = append(keys, k)
		}
	}
	sort.Strings(keys)
	var out []int32
	for _, k := range keys {
		for _, s := range ix.byName[k] {
			if len(out) >= limit {
				return out
			}
			out = append(out, s)
		}
	}
	return out
}

func normalize(s string) string {
	return strings.ToLower(strings.Join(strings.Fields(s), " "))
}
