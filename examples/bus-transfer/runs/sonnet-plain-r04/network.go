package main

// In-memory timetable, organised for fast searching.

import (
	"encoding/binary"
	"fmt"
	"io/fs"
	"math"
	"slices"
	"strconv"
	"time"
)

type Stop struct {
	ID, Name  string
	Lat, Lon  float64
	parent    int32
	station   bool
	boardable bool
}

type stopTime struct{ arr, dep int32 } // seconds since the start of the service day

type tripInfo struct {
	route, headsign string
	service         int32 // -1 = runs every day
}

const (
	noBoard byte = 1 << iota
	noExit
)

// pattern is a group of trips calling at the same stops in the same order, where
// no trip overtakes another. So the first trip you can catch is the best one.
type pattern struct {
	stops []int32
	flags []byte
	trips []tripInfo
	times []stopTime // times[trip*len(stops)+position]
}

func (p *pattern) at(trip, pos int) stopTime { return p.times[trip*len(p.stops)+pos] }

type patternRef struct{ pattern, pos int32 }

type walk struct {
	to   int32
	secs int32
}

type Network struct {
	Stops    []Stop
	stopIdx  map[string]int32
	patterns []pattern
	serving  [][]patternRef // per stop
	walks    [][]walk       // per stop
	change   []int32        // seconds to change at the same stop; -1 = not allowed

	services    []service
	serviceIdx  map[string]int32
	hasCalendar bool
	loc         *time.Location
	opt         Options
	maxTime     int32
	approximate bool // some times come from headways, not a fixed timetable
	TripCount   int
	Warnings    []string
}

func (n *Network) warnf(f string, a ...any) { n.Warnings = append(n.Warnings, fmt.Sprintf(f, a...)) }

type pendingTrip struct {
	info  tripInfo
	times []stopTime
}

type builder struct {
	n      *Network
	groups map[string]int
	keys   []struct {
		stops []int32
		flags []byte
		trips []pendingTrip
	}
}

func newBuilder(n *Network) *builder { return &builder{n: n, groups: map[string]int{}} }

func (b *builder) add(stops []int32, flags []byte, info tripInfo, times []stopTime) {
	key := make([]byte, 0, len(stops)*5)
	for i, s := range stops {
		key = binary.LittleEndian.AppendUint32(key, uint32(s))
		key = append(key, flags[i])
	}
	g, ok := b.groups[string(key)]
	if !ok {
		g = len(b.keys)
		b.groups[string(key)] = g
		b.keys = append(b.keys, struct {
			stops []int32
			flags []byte
			trips []pendingTrip
		}{stops: stops, flags: flags})
	}
	b.keys[g].trips = append(b.keys[g].trips, pendingTrip{info, times})
	b.n.maxTime = max(b.n.maxTime, times[len(times)-1].dep)
	b.n.TripCount++
}

func notLater(a, b []stopTime) bool {
	for i := range a {
		if a[i].arr > b[i].arr || a[i].dep > b[i].dep {
			return false
		}
	}
	return true
}

func (b *builder) finish() {
	n := b.n
	n.serving = make([][]patternRef, len(n.Stops))
	for g := range b.keys {
		k := &b.keys[g]
		slices.SortStableFunc(k.trips, func(x, y pendingTrip) int {
			return slices.CompareFunc(x.times, y.times, func(a, c stopTime) int {
				if a.dep != c.dep {
					return int(a.dep - c.dep)
				}
				return int(a.arr - c.arr)
			})
		})
		// Split so that, within each chain, trips never overtake.
		var chains [][]pendingTrip
	next:
		for _, t := range k.trips {
			for c := range chains {
				if notLater(chains[c][len(chains[c])-1].times, t.times) {
					chains[c] = append(chains[c], t)
					continue next
				}
			}
			chains = append(chains, []pendingTrip{t})
		}
		for _, chain := range chains {
			p := pattern{stops: k.stops, flags: k.flags,
				trips: make([]tripInfo, 0, len(chain)),
				times: make([]stopTime, 0, len(chain)*len(k.stops))}
			for _, t := range chain {
				p.trips = append(p.trips, t.info)
				p.times = append(p.times, t.times...)
			}
			id := int32(len(n.patterns))
			n.patterns = append(n.patterns, p)
			for pos, s := range p.stops {
				n.serving[s] = append(n.serving[s], patternRef{id, int32(pos)})
			}
		}
		k.trips = nil
	}
}

func metres(a, b Stop) float64 {
	const r = 6371000
	rad := math.Pi / 180
	x := (b.Lon - a.Lon) * rad
	if x > math.Pi {
		x -= 2 * math.Pi
	} else if x < -math.Pi {
		x += 2 * math.Pi
	}
	x *= math.Cos((a.Lat + b.Lat) / 2 * rad)
	y := (b.Lat - a.Lat) * rad
	return r * math.Hypot(x, y)
}

// buildFootpaths collects where passengers can walk between stops: platforms of
// the same station, optionally nearby stops, and transfers.txt (which wins).
func (n *Network) buildFootpaths(fsys fs.FS) error {
	n.change = make([]int32, len(n.Stops))
	for i := range n.change {
		n.change[i] = int32(n.opt.MinChange)
	}
	type pair struct{ a, b int32 }
	edges := map[pair]int32{}
	estimate := func(a, b int32) int32 {
		d := metres(n.Stops[a], n.Stops[b])
		if math.IsNaN(d) {
			return int32(n.opt.MinChange)
		}
		return int32(math.Ceil(d / n.opt.WalkSpeed))
	}

	children := map[int32][]int32{}
	for i, s := range n.Stops {
		if s.parent >= 0 && s.boardable {
			children[s.parent] = append(children[s.parent], int32(i))
		}
	}
	for _, c := range children {
		for _, a := range c {
			for _, b := range c {
				if a != b {
					edges[pair{a, b}] = estimate(a, b)
				}
			}
		}
	}

	if r := n.opt.WalkRadius; r > 0 {
		// Sort by latitude so only a narrow band needs comparing.
		var order []int32
		for i, s := range n.Stops {
			if s.boardable && !math.IsNaN(s.Lat) {
				order = append(order, int32(i))
			}
		}
		slices.SortFunc(order, func(a, b int32) int {
			switch x, y := n.Stops[a].Lat, n.Stops[b].Lat; {
			case x < y:
				return -1
			case x > y:
				return 1
			}
			return 0
		})
		band := r / 111000
		for i, a := range order {
			for _, b := range order[i+1:] {
				if n.Stops[b].Lat-n.Stops[a].Lat > band {
					break
				}
				if metres(n.Stops[a], n.Stops[b]) <= r {
					edges[pair{a, b}] = estimate(a, b)
					edges[pair{b, a}] = estimate(a, b)
				}
			}
		}
	}

	ignored := 0
	// A station in transfers.txt stands for all of its platforms.
	expand := func(s int32) []int32 {
		if n.Stops[s].station {
			return children[s]
		}
		return []int32{s}
	}
	// Station-wide rows first, so that rows naming exact stops override them.
	for _, stationPass := range []bool{true, false} {
		err := each(fsys, "transfers.txt", []string{"from_stop_id", "to_stop_id"}, true, func(t *table) error {
			a, ok1 := n.stopIdx[t.get("from_stop_id")]
			b, ok2 := n.stopIdx[t.get("to_stop_id")]
			typ := t.get("transfer_type")
			specific := t.get("from_route_id")+t.get("to_route_id")+t.get("from_trip_id")+t.get("to_trip_id") != ""
			if !ok1 || !ok2 || specific || typ == "4" || typ == "5" {
				if !stationPass {
					ignored++
				}
				return nil
			}
			if (n.Stops[a].station || n.Stops[b].station) != stationPass {
				return nil
			}
			secs, err := strconv.Atoi(t.get("min_transfer_time"))
			given := err == nil && secs >= 0
			for _, x := range expand(a) {
				for _, y := range expand(b) {
					switch {
					case x == y && typ == "3":
						n.change[x] = -1
					case x == y:
						if typ == "2" && given {
							n.change[x] = int32(max(secs, n.opt.MinChange))
						}
					case typ == "3":
						delete(edges, pair{x, y})
					case typ == "2" && given:
						edges[pair{x, y}] = int32(secs)
					default:
						edges[pair{x, y}] = estimate(x, y)
					}
				}
			}
			return nil
		})
		if err != nil {
			return err
		}
	}
	if ignored > 0 {
		n.warnf("%d transfers.txt rows (route/trip specific, in-seat or unknown stop) were ignored", ignored)
	}

	n.walks = make([][]walk, len(n.Stops))
	for p, s := range edges {
		n.walks[p.a] = append(n.walks[p.a], walk{p.b, s})
	}
	for _, w := range n.walks {
		slices.SortFunc(w, func(a, b walk) int { return int(a.to - b.to) })
	}
	return nil
}
