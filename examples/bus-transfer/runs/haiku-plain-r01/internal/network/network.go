// Package network holds an immutable, search-ready timetable: stops, trip
// instances, their services (days of operation), walking links between stops,
// and the flat list of connections that the journey search scans.
package network

import (
	"cmp"
	"container/heap"
	"fmt"
	"math"
	"slices"
	"sort"
	"strings"
	"time"
)

// DaySecs is the number of seconds in a day. Times in the network are seconds
// since midnight of the service day; values >= DaySecs are after midnight
// (GTFS allows e.g. 25:10:00 for trips that end on the next calendar day).
const DaySecs = 86400

// Stop is a place where passengers can board or alight.
type Stop struct {
	ID, Name string
	Lat, Lon float64
}

// StopTime is one visit of a trip at a stop.
type StopTime struct {
	Stop     int32
	Arr, Dep int32
}

// Trip is one scheduled vehicle run.
type Trip struct {
	ID, Route string
	Service   int32
	Stops     []StopTime
}

// Service describes on which dates a set of trips runs (GTFS calendar.txt and
// calendar_dates.txt).
type Service struct {
	ID       string
	Weekdays [7]bool // indexed by time.Weekday (Sunday = 0)
	From, To int     // inclusive date range as YYYYMMDD
	Added    map[int]bool
	Removed  map[int]bool
}

// RunsOn reports whether the service operates on the given calendar date.
func (s *Service) RunsOn(date time.Time) bool {
	d := DateInt(date)
	if s.Removed[d] {
		return false
	}
	if s.Added[d] {
		return true
	}
	return d >= s.From && d <= s.To && s.Weekdays[date.Weekday()]
}

// DateInt converts a date to YYYYMMDD.
func DateInt(t time.Time) int {
	return t.Year()*10000 + int(t.Month())*100 + t.Day()
}

// Footpath is a walking link between two stops, in seconds.
type Footpath struct {
	A, B int32
	Secs int32
}

// Network is the immutable, search-ready timetable.
type Network struct {
	Stops    []Stop
	Trips    []Trip
	Services []Service

	conns []conn // all hops of all trips, sorted by departure time

	// Walking closure: for stop s, entries fpOff[s]..fpOff[s+1] of fpTo/fpSecs
	// are the stops reachable on foot (shortest walking time, excluding s
	// itself), limited to the builder's maximum walking time.
	fpOff  []int32
	fpTo   []int32
	fpSecs []int32
}

// conn is one hop of a trip: it leaves from at dep and arrives at to at arr.
type conn struct {
	dep, arr int32
	from, to int32
	trip     int32
	svc      int32
}

// Walk returns the walking closure of a stop: parallel slices of destination
// stops and walking times in seconds (the stop itself is not included).
func (n *Network) Walk(stop int32) (to []int32, secs []int32) {
	lo, hi := n.fpOff[stop], n.fpOff[stop+1]
	return n.fpTo[lo:hi], n.fpSecs[lo:hi]
}

// NumConnections returns the number of hops in the network.
func (n *Network) NumConnections() int { return len(n.conns) }

// FindStops resolves a user-supplied name. It matches a stop_id exactly, and
// otherwise every stop whose name equals the query ignoring case.
func (n *Network) FindStops(query string) []int32 {
	q := strings.TrimSpace(query)
	for i := range n.Stops {
		if n.Stops[i].ID == q {
			return []int32{int32(i)}
		}
	}
	var out []int32
	for i := range n.Stops {
		if strings.EqualFold(n.Stops[i].Name, q) {
			out = append(out, int32(i))
		}
	}
	return out
}

// SuggestStops returns up to limit stops whose name contains the query text.
func (n *Network) SuggestStops(query string, limit int) []int32 {
	q := strings.ToLower(strings.TrimSpace(query))
	var out []int32
	for i := range n.Stops {
		if strings.Contains(strings.ToLower(n.Stops[i].Name), q) {
			out = append(out, int32(i))
			if len(out) == limit {
				break
			}
		}
	}
	return out
}

// Builder assembles a Network. Stops must be added before trips that use them.
type Builder struct {
	stops     []Stop
	stopIdx   map[string]int32
	services  []Service
	svcIdx    map[string]int32
	trips     []Trip
	footpaths []Footpath
	maxWalk   int32
}

// NewBuilder returns an empty builder. The walking limit defaults to zero
// (no walking between stops) until SetMaxWalk is called.
func NewBuilder() *Builder {
	return &Builder{stopIdx: map[string]int32{}, svcIdx: map[string]int32{}}
}

// AddStop registers a stop. Adding the same ID twice returns an error.
func (b *Builder) AddStop(id, name string, lat, lon float64) (int32, error) {
	if _, ok := b.stopIdx[id]; ok {
		return 0, fmt.Errorf("duplicate stop id %q", id)
	}
	b.stopIdx[id] = int32(len(b.stops))
	b.stops = append(b.stops, Stop{ID: id, Name: name, Lat: lat, Lon: lon})
	return b.stopIdx[id], nil
}

// StopIndex looks up a stop added earlier.
func (b *Builder) StopIndex(id string) (int32, bool) {
	i, ok := b.stopIdx[id]
	return i, ok
}

// StopPos returns the latitude and longitude of a stop added earlier.
func (b *Builder) StopPos(i int32) [2]float64 {
	return [2]float64{b.stops[i].Lat, b.stops[i].Lon}
}

// Service returns the index of the named service, creating an empty one
// (which runs on no date) if it does not exist yet.
func (b *Builder) Service(id string) int32 {
	if i, ok := b.svcIdx[id]; ok {
		return i
	}
	b.svcIdx[id] = int32(len(b.services))
	b.services = append(b.services, Service{ID: id, Added: map[int]bool{}, Removed: map[int]bool{}})
	return b.svcIdx[id]
}

// SetService replaces the calendar of a service, keeping its index.
func (b *Builder) SetService(s Service) {
	idx := b.Service(s.ID)
	if s.Added == nil {
		s.Added = map[int]bool{}
	}
	if s.Removed == nil {
		s.Removed = map[int]bool{}
	}
	b.services[idx] = s
}

// AddTrip registers a trip. Stop times must reference stops already added.
// Times that go backwards are clamped to the previous time, so that every hop
// has a non-negative duration.
func (b *Builder) AddTrip(id, route, service string, stops []StopTime) error {
	if len(stops) < 2 {
		return nil // a trip with fewer than two stops carries no passengers
	}
	st := make([]StopTime, len(stops))
	copy(st, stops)
	prev := int32(math.MinInt32)
	for i := range st {
		if st[i].Stop < 0 || int(st[i].Stop) >= len(b.stops) {
			return fmt.Errorf("trip %q: unknown stop index %d", id, st[i].Stop)
		}
		if st[i].Arr < prev {
			st[i].Arr = prev
		}
		if st[i].Dep < st[i].Arr {
			st[i].Dep = st[i].Arr
		}
		prev = st[i].Dep
	}
	b.trips = append(b.trips, Trip{ID: id, Route: route, Service: b.Service(service), Stops: st})
	return nil
}

// AddFootpath adds a walking link (usable in both directions).
func (b *Builder) AddFootpath(a, c int32, secs int32) {
	if a == c {
		return
	}
	if secs < 0 {
		secs = 0
	}
	b.footpaths = append(b.footpaths, Footpath{A: a, B: c, Secs: secs})
}

// SetMaxWalk sets the largest total walking time (seconds) considered between
// two vehicle legs. Longer walks are ignored.
func (b *Builder) SetMaxWalk(secs int32) { b.maxWalk = secs }

// AddGeoFootpaths links every pair of stops within maxMeters straight-line
// distance, with walking time distance/speedMps.
func (b *Builder) AddGeoFootpaths(maxMeters, speedMps float64) {
	if maxMeters <= 0 || speedMps <= 0 {
		return
	}
	// Equirectangular projection into metres, then a grid whose cell size is
	// the search radius, so each stop only needs its 3x3 neighbourhood.
	var latSum float64
	for _, s := range b.stops {
		latSum += s.Lat
	}
	lat0 := 0.0
	if len(b.stops) > 0 {
		lat0 = latSum / float64(len(b.stops))
	}
	const mPerDeg = 111320.0
	cosLat := math.Cos(lat0 * math.Pi / 180)
	type cell struct{ x, y int64 }
	xy := make([][2]float64, len(b.stops))
	grid := map[cell][]int32{}
	for i, s := range b.stops {
		x := s.Lon * mPerDeg * cosLat
		y := s.Lat * mPerDeg
		xy[i] = [2]float64{x, y}
		c := cell{int64(math.Floor(x / maxMeters)), int64(math.Floor(y / maxMeters))}
		grid[c] = append(grid[c], int32(i))
	}
	for i, s := range b.stops {
		c := cell{int64(math.Floor(xy[i][0] / maxMeters)), int64(math.Floor(xy[i][1] / maxMeters))}
		for dx := int64(-1); dx <= 1; dx++ {
			for dy := int64(-1); dy <= 1; dy++ {
				for _, j := range grid[cell{c.x + dx, c.y + dy}] {
					if j <= int32(i) {
						continue
					}
					d := HaversineMeters(s.Lat, s.Lon, b.stops[j].Lat, b.stops[j].Lon)
					if d <= maxMeters {
						b.AddFootpath(int32(i), j, WalkSecs(d, speedMps))
					}
				}
			}
		}
	}
}

// WalkSecs converts a distance into whole seconds of walking, rounding up.
func WalkSecs(meters, speedMps float64) int32 {
	return int32(math.Ceil(meters / speedMps))
}

// HaversineMeters is the great-circle distance between two coordinates.
func HaversineMeters(lat1, lon1, lat2, lon2 float64) float64 {
	const r = 6371000.0
	toRad := math.Pi / 180
	dLat := (lat2 - lat1) * toRad
	dLon := (lon2 - lon1) * toRad
	a := math.Sin(dLat/2)*math.Sin(dLat/2) +
		math.Cos(lat1*toRad)*math.Cos(lat2*toRad)*math.Sin(dLon/2)*math.Sin(dLon/2)
	return 2 * r * math.Asin(math.Min(1, math.Sqrt(a)))
}

// Build produces the immutable network: it expands trips into hops, sorts the
// hops by departure time and computes the walking closure of every stop.
func (b *Builder) Build() *Network {
	n := &Network{Stops: b.stops, Trips: b.trips, Services: b.services}

	total := 0
	for i := range b.trips {
		total += len(b.trips[i].Stops) - 1
	}
	n.conns = make([]conn, 0, total)
	for i := range b.trips {
		t := &b.trips[i]
		for j := 0; j+1 < len(t.Stops); j++ {
			a, c := t.Stops[j], t.Stops[j+1]
			n.conns = append(n.conns, conn{
				dep: a.Dep, arr: c.Arr, from: a.Stop, to: c.Stop,
				trip: int32(i), svc: t.Service,
			})
		}
	}
	slices.SortFunc(n.conns, func(x, y conn) int { return cmp.Compare(x.dep, y.dep) })

	n.buildWalkClosure(b.footpaths, b.maxWalk)
	return n
}

// buildWalkClosure computes, for every stop, the shortest walking time to each
// stop reachable within maxWalk seconds. It runs one bounded Dijkstra per stop.
func (n *Network) buildWalkClosure(links []Footpath, maxWalk int32) {
	ns := len(n.Stops)
	adj := make([][]Footpath, ns) // reuse Footpath as (to, secs) pairs: A=from, B=to
	for _, f := range links {
		adj[f.A] = append(adj[f.A], Footpath{A: f.A, B: f.B, Secs: f.Secs})
		adj[f.B] = append(adj[f.B], Footpath{A: f.B, B: f.A, Secs: f.Secs})
	}

	n.fpOff = make([]int32, ns+1)
	dist := make([]int32, ns)
	for i := range dist {
		dist[i] = math.MaxInt32
	}
	var touched []int32
	var pq distHeap

	for s := 0; s < ns; s++ {
		n.fpOff[s] = int32(len(n.fpTo))
		if maxWalk <= 0 || len(adj[s]) == 0 {
			continue
		}
		dist[s] = 0
		touched = append(touched[:0], int32(s))
		pq = append(pq[:0], distItem{0, int32(s)})
		for len(pq) > 0 {
			it := heap.Pop(&pq).(distItem)
			if it.d != dist[it.v] {
				continue
			}
			for _, e := range adj[it.v] {
				nd := it.d + e.Secs
				if nd > maxWalk || nd >= dist[e.B] {
					continue
				}
				if dist[e.B] == math.MaxInt32 {
					touched = append(touched, e.B)
				}
				dist[e.B] = nd
				heap.Push(&pq, distItem{nd, e.B})
			}
		}
		// Collect results in a stable order (by stop index).
		res := make([]int32, 0, len(touched)-1)
		for _, v := range touched {
			if v != int32(s) {
				res = append(res, v)
			}
		}
		sort.Slice(res, func(i, j int) bool { return res[i] < res[j] })
		for _, v := range res {
			n.fpTo = append(n.fpTo, v)
			n.fpSecs = append(n.fpSecs, dist[v])
		}
		for _, v := range touched {
			dist[v] = math.MaxInt32
		}
	}
	n.fpOff[ns] = int32(len(n.fpTo))
}

type distItem struct {
	d int32
	v int32
}

type distHeap []distItem

func (h distHeap) Len() int            { return len(h) }
func (h distHeap) Less(i, j int) bool  { return h[i].d < h[j].d }
func (h distHeap) Swap(i, j int)       { h[i], h[j] = h[j], h[i] }
func (h *distHeap) Push(x interface{}) { *h = append(*h, x.(distItem)) }
func (h *distHeap) Pop() interface{} {
	old := *h
	it := old[len(old)-1]
	*h = old[:len(old)-1]
	return it
}
