package main

import (
	"fmt"
	"io/fs"
	"math"
	"slices"
	"strconv"
	"time"
)

type Options struct {
	MinChange  int     // seconds needed to change buses
	WalkRadius float64 // metres; 0 = only walk where the feed says so
}

type Stop struct {
	ID, Name, Parent string
	Lat, Lon         float64
	HasPos           bool
}

type Service struct {
	start, end int // days since 1970; zero values = no weekly calendar
	weekday    [7]bool
	added      map[int]bool // exceptions: true = runs, false = removed
}

func (s *Service) runs(day int) bool {
	if v, ok := s.added[day]; ok {
		return v
	}
	return day >= s.start && day <= s.end && s.weekday[(day+4)%7] // day 0 was a Thursday
}

type Trip struct {
	ID, Route string
	Service   int32
	arr, dep  []int32 // seconds after the start of the service day
}

// Pattern: trips serving the same stops that never overtake each other, even
// across consecutive days. RAPTOR relies on this ordering.
type Pattern struct {
	stops        []int32
	pickup, drop []bool
	trips        []Trip
}

type visit struct{ pattern, pos int32 }

// Change: after leaving a bus at one stop you can board at stop `to`.
type Change struct {
	to   int32
	need int32 // minimum seconds between the two buses
	walk int32 // walking time, used at the start and end of a journey
}

type Network struct {
	Stops    []Stop
	Warnings []string
	stopIdx  map[string]int32
	services []Service
	patterns []Pattern
	visits   [][]visit  // per stop
	changes  [][]Change // per stop, including itself
	maxTime  int32
	loc      *time.Location
}

func (n *Network) warn(f string, a ...any) { n.Warnings = append(n.Warnings, fmt.Sprintf(f, a...)) }

// A day is at least 23h long (clock changes).
const minDay = 23 * 3600

type builder struct {
	n      *Network
	groups map[string]int
	list   []*Pattern
}

func newBuilder(n *Network) *builder { return &builder{n: n, groups: map[string]int{}} }

func (b *builder) add(st []rawStopTime, t Trip) {
	key := make([]byte, 0, len(st)*8)
	for _, x := range st {
		key = strconv.AppendInt(key, int64(x.stop), 36)
		flags := byte('a')
		if x.pickup {
			flags++
		}
		if x.drop {
			flags += 2
		}
		key = append(key, ',', flags)
	}
	g, ok := b.groups[string(key)]
	if !ok {
		g = len(b.list)
		b.groups[string(key)] = g
		p := &Pattern{}
		for _, x := range st {
			p.stops = append(p.stops, x.stop)
			p.pickup = append(p.pickup, x.pickup)
			p.drop = append(p.drop, x.drop)
		}
		b.list = append(b.list, p)
	}
	b.list[g].trips = append(b.list[g].trips, t)
}

// fits reports whether t may follow the trips of an ordered chain.
func fits(chain []Trip, t Trip) bool {
	first, last := chain[0], chain[len(chain)-1]
	for i := range t.dep {
		if t.arr[i] < last.arr[i] || t.dep[i] < last.dep[i] ||
			t.arr[i] > first.arr[i]+minDay || t.dep[i] > first.dep[i]+minDay {
			return false
		}
	}
	return true
}

func (b *builder) finish() {
	n := b.n
	for _, g := range b.list {
		slices.SortFunc(g.trips, func(x, y Trip) int {
			if c := slices.Compare(x.dep, y.dep); c != 0 {
				return c
			}
			return slices.Compare(x.arr, y.arr)
		})
		var chains [][]Trip
	next:
		for _, t := range g.trips {
			n.maxTime = max(n.maxTime, t.dep[len(t.dep)-1])
			for i := range chains {
				if fits(chains[i], t) {
					chains[i] = append(chains[i], t)
					continue next
				}
			}
			chains = append(chains, []Trip{t})
		}
		for _, c := range chains {
			n.patterns = append(n.patterns, Pattern{g.stops, g.pickup, g.drop, c})
		}
	}
	n.visits = make([][]visit, len(n.Stops))
	for p := range n.patterns {
		for i, s := range n.patterns[p].stops {
			n.visits[s] = append(n.visits[s], visit{int32(p), int32(i)})
		}
	}
}

func metres(a, b Stop) float64 {
	const k = 111320.0
	dx := (a.Lon - b.Lon) * k * math.Cos((a.Lat+b.Lat)*math.Pi/360)
	return math.Hypot(dx, (a.Lat-b.Lat)*k)
}

// buildChanges combines same-stop changes, shared stations, optional walking
// by distance, and transfers.txt (which wins).
func (n *Network) buildChanges(fsys fs.FS, opt Options) error {
	min := int32(opt.MinChange)
	m := make([]map[int32]Change, len(n.Stops))
	set := func(a, b, need, walk int32) {
		if m[a] == nil {
			m[a] = map[int32]Change{}
		}
		m[a][b] = Change{b, max(min, need), walk}
	}

	if r := opt.WalkRadius; r > 0 {
		type cell struct{ x, y int }
		grid := map[cell][]int32{}
		dLat := r / 111320.0
		// Longitude degrees shrink with latitude; size cells for the worst case.
		cos := 1.0
		for _, s := range n.Stops {
			if s.HasPos {
				cos = math.Min(cos, math.Max(0.05, math.Cos(s.Lat*math.Pi/180)))
			}
		}
		at := func(s Stop) cell { return cell{int(math.Floor(s.Lon / (dLat / cos))), int(math.Floor(s.Lat / dLat))} }
		for i, s := range n.Stops {
			if s.HasPos {
				grid[at(s)] = append(grid[at(s)], int32(i))
			}
		}
		for i, s := range n.Stops {
			if !s.HasPos {
				continue
			}
			c := at(s)
			for dx := -1; dx <= 1; dx++ {
				for dy := -1; dy <= 1; dy++ {
					for _, j := range grid[cell{c.x + dx, c.y + dy}] {
						if d := metres(s, n.Stops[j]); j != int32(i) && d <= r {
							w := int32(math.Ceil(d * 1.3 / 1.2)) // detour factor, 1.2 m/s
							set(int32(i), j, w, w)
						}
					}
				}
			}
		}
	}

	stations := map[string][]int32{}
	for i, s := range n.Stops {
		if s.Parent != "" {
			stations[s.Parent] = append(stations[s.Parent], int32(i))
		}
	}
	for _, kids := range stations {
		for _, a := range kids {
			for _, b := range kids {
				set(a, b, min, 0)
			}
		}
	}
	for i := range n.Stops {
		set(int32(i), int32(i), min, 0)
	}

	// A station id in transfers.txt stands for all of its platforms.
	expand := func(id string) []int32 {
		if k, ok := stations[id]; ok {
			return k
		}
		if i, ok := n.stopIdx[id]; ok {
			return []int32{i}
		}
		return nil
	}
	specific, unknown := 0, 0
	// Station-wide rows first, so that rows naming exact stops override them.
	for _, stationPass := range []bool{true, false} {
		err := optional(table(fsys, "transfers.txt", []string{"from_stop_id", "to_stop_id"}, func(g func(string) string) error {
			fromID, toID := g("from_stop_id"), g("to_stop_id")
			if (len(stations[fromID]) > 0 || len(stations[toID]) > 0) != stationPass {
				return nil
			}
			typ := g("transfer_type")
			if g("from_route_id")+g("to_route_id")+g("from_trip_id")+g("to_trip_id") != "" || typ == "4" || typ == "5" {
				if !stationPass {
					specific++
				}
				return nil
			}
			from, to := expand(fromID), expand(toID)
			if from == nil || to == nil {
				unknown++
				return nil
			}
			secs := 0
			if v := g("min_transfer_time"); v != "" {
				var err error
				if secs, err = strconv.Atoi(v); err != nil || secs < 0 {
					return fmt.Errorf("bad min_transfer_time %q", v)
				}
			}
			for _, a := range from {
				for _, b := range to {
					if typ == "3" {
						delete(m[a], b)
					} else {
						set(a, b, int32(secs), int32(secs))
					}
				}
			}
			return nil
		}))
		if err != nil {
			return err
		}
	}
	if specific > 0 {
		n.warn("%d route/trip-specific or in-seat rows in transfers.txt were ignored", specific)
	}
	if unknown > 0 {
		n.warn("%d rows in transfers.txt name unknown stops", unknown)
	}

	n.changes = make([][]Change, len(n.Stops))
	for i := range m {
		for _, c := range m[i] {
			n.changes[i] = append(n.changes[i], c)
		}
		slices.SortFunc(n.changes[i], func(a, b Change) int { return int(a.to - b.to) })
	}
	return nil
}
