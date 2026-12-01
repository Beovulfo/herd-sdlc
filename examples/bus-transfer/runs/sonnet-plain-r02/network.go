package main

import (
	"math"
	"slices"
)

const day = 86400

type Stop struct {
	ID, Name, Parent string
	Lat, Lon         float64
	HasPos           bool
}

type Route struct{ ID, Name string }

// StopTime is one call of a trip. Times are seconds after the start of the service day.
type StopTime struct {
	Stop           int32
	Arr, Dep       int32
	NoBoard, NoOff bool
}

type Trip struct {
	ID, Headsign   string
	Route, Service int32
	Times          []StopTime
}

// Pattern groups trips that call at the same stops and never overtake each other,
// so that at every position the trips are sorted by both arrival and departure.
type Pattern struct {
	Stops          []int32
	NoBoard, NoOff []bool
	Trips          []*Trip
}

type visit struct{ pattern, pos int32 }

type walk struct{ to, secs int32 }

// Network is read-only once built, so it can serve concurrent searches.
type Network struct {
	Stops    []Stop
	Routes   []Route
	Services []Service
	Patterns []Pattern
	visits   [][]visit // per stop
	walks    [][]walk  // per stop: footpaths to other stops
	change   []int32   // per stop: time needed to change there, -1 = changing not allowed
	minWalk  int32     // a walk between two buses takes at least this long
	MaxTime  int32     // latest time in any trip
	Warnings []string
}

// buildPatterns turns trips into non-overtaking patterns.
func (n *Network) buildPatterns(trips []*Trip) {
	groups := map[string][]*Trip{}
	var keys []string
	var buf []byte
	for _, t := range trips {
		buf = buf[:0]
		for _, st := range t.Times {
			var f byte
			if st.NoBoard {
				f |= 1
			}
			if st.NoOff {
				f |= 2
			}
			buf = append(buf, byte(st.Stop), byte(st.Stop>>8), byte(st.Stop>>16), byte(st.Stop>>24), f)
			n.MaxTime = max(n.MaxTime, st.Dep, st.Arr)
		}
		k := string(buf)
		if _, ok := groups[k]; !ok {
			keys = append(keys, k)
		}
		groups[k] = append(groups[k], t)
	}
	n.visits = make([][]visit, len(n.Stops))
	for _, k := range keys {
		g := groups[k]
		slices.SortStableFunc(g, func(a, b *Trip) int {
			for i := range a.Times {
				if d := a.Times[i].Dep - b.Times[i].Dep; d != 0 {
					return int(d)
				}
				if d := a.Times[i].Arr - b.Times[i].Arr; d != 0 {
					return int(d)
				}
			}
			return 0
		})
		var split [][]*Trip
	next:
		for _, t := range g {
			for i, s := range split {
				if notBefore(t, s[len(s)-1]) {
					split[i] = append(s, t)
					continue next
				}
			}
			split = append(split, []*Trip{t})
		}
		for _, ts := range split {
			p := Pattern{Trips: ts}
			id := int32(len(n.Patterns))
			for i, st := range ts[0].Times {
				p.Stops = append(p.Stops, st.Stop)
				p.NoBoard = append(p.NoBoard, st.NoBoard)
				p.NoOff = append(p.NoOff, st.NoOff)
				n.visits[st.Stop] = append(n.visits[st.Stop], visit{id, int32(i)})
			}
			n.Patterns = append(n.Patterns, p)
		}
	}
}

func notBefore(t, u *Trip) bool {
	for i := range t.Times {
		if t.Times[i].Arr < u.Times[i].Arr || t.Times[i].Dep < u.Times[i].Dep {
			return false
		}
	}
	return true
}

func metres(a, b Stop) float64 {
	const r = 6371000
	x := (b.Lon - a.Lon) * math.Pi / 180 * math.Cos((a.Lat+b.Lat)*math.Pi/360)
	y := (b.Lat - a.Lat) * math.Pi / 180
	return r * math.Hypot(x, y)
}
