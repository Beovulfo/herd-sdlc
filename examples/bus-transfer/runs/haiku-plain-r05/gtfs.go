package busplan

import (
	"bufio"
	"encoding/csv"
	"fmt"
	"io"
	"math"
	"os"
	"path/filepath"
	"sort"
	"strconv"
	"strings"
)

// Options controls how a feed is loaded.
type Options struct {
	// WalkRadiusM links every pair of stops closer than this many metres with
	// a walking transfer. Zero disables it. transfers.txt is always used.
	WalkRadiusM float64
	// WalkSpeedMPS converts distances into walking times. Default 1.2.
	WalkSpeedMPS float64
}

type stopRow struct {
	seq      int
	stop     int32
	arr, dep int
}

// tripDef is a trip from trips.txt with its (template) stop times.
type tripDef struct {
	id       string
	route    int32
	service  int32
	headsign string
	rows     []stopRow
	stops    []int32
	arr, dep []int
	valid    bool
}

type freqDef struct {
	def, start, end, headway int
}

// Load reads a GTFS feed directory. stops.txt, routes.txt, trips.txt and
// stop_times.txt are required; calendar.txt, calendar_dates.txt,
// frequencies.txt and transfers.txt are optional. Individual records that
// cannot be used are skipped and counted in Network.Warnings.
func Load(dir string, opt Options) (*Network, error) {
	if opt.WalkSpeedMPS <= 0 {
		opt.WalkSpeedMPS = 1.2
	}
	n := newNetwork()
	if err := n.readStops(dir); err != nil {
		return nil, err
	}
	if err := n.readRoutes(dir); err != nil {
		return nil, err
	}
	if err := n.readCalendar(dir); err != nil {
		return nil, err
	}
	defs, idx, err := n.readTrips(dir)
	if err != nil {
		return nil, err
	}
	if err := n.readStopTimes(dir, defs, idx); err != nil {
		return nil, err
	}
	freqs, err := n.readFrequencies(dir, idx)
	if err != nil {
		return nil, err
	}
	n.buildRuns(defs, freqs)
	sort.SliceStable(n.conns, func(i, j int) bool { return n.conns[i].dep < n.conns[j].dep })
	if err := n.buildFootpaths(dir, opt); err != nil {
		return nil, err
	}
	n.served = make([]bool, len(n.Stops))
	for _, c := range n.conns {
		n.served[c.from] = true
		n.served[c.to] = true
	}
	return n, nil
}

type row struct {
	cols map[string]int
	rec  []string
}

func (r row) get(col string) string {
	i, ok := r.cols[col]
	if !ok || i >= len(r.rec) {
		return ""
	}
	return strings.TrimSpace(r.rec[i])
}

// readTable streams a CSV file, calling fn for each record. A missing optional
// file is not an error.
func readTable(dir, name string, required bool, need []string, fn func(r row) error) error {
	f, err := os.Open(filepath.Join(dir, name))
	if err != nil {
		if os.IsNotExist(err) && !required {
			return nil
		}
		return err
	}
	defer f.Close()
	br := bufio.NewReaderSize(f, 1<<20)
	if b, err := br.Peek(3); err == nil && b[0] == 0xEF && b[1] == 0xBB && b[2] == 0xBF {
		_, _ = br.Discard(3)
	}
	r := csv.NewReader(br)
	r.FieldsPerRecord = -1
	r.ReuseRecord = true
	r.LazyQuotes = true
	hdr, err := r.Read()
	if err != nil {
		return fmt.Errorf("%s: reading header: %w", name, err)
	}
	cols := make(map[string]int, len(hdr))
	for i, h := range hdr {
		cols[strings.TrimSpace(h)] = i
	}
	for _, c := range need {
		if _, ok := cols[c]; !ok {
			return fmt.Errorf("%s: missing column %q", name, c)
		}
	}
	for {
		rec, err := r.Read()
		if err == io.EOF {
			return nil
		}
		if err != nil {
			return fmt.Errorf("%s: %w", name, err)
		}
		if err := fn(row{cols, rec}); err != nil {
			return fmt.Errorf("%s: %w", name, err)
		}
	}
}

// parseClock parses a GTFS time such as "08:05:00" or "25:10:00" (times past
// midnight are allowed). An empty field returns noTime.
func parseClock(s string) (int, error) {
	if s == "" {
		return noTime, nil
	}
	p := strings.Split(s, ":")
	if len(p) != 3 {
		return 0, fmt.Errorf("bad time %q", s)
	}
	var v [3]int
	for i := range p {
		x, err := strconv.Atoi(p[i])
		if err != nil || x < 0 {
			return 0, fmt.Errorf("bad time %q", s)
		}
		v[i] = x
	}
	return v[0]*3600 + v[1]*60 + v[2], nil
}

func parseDate(s string) (int, error) {
	if len(s) != 8 {
		return 0, fmt.Errorf("bad date %q", s)
	}
	v, err := strconv.Atoi(s)
	if err != nil {
		return 0, fmt.Errorf("bad date %q", s)
	}
	return v, nil
}

func (n *Network) readStops(dir string) error {
	return readTable(dir, "stops.txt", true, []string{"stop_id"}, func(r row) error {
		id := r.get("stop_id")
		if _, dup := n.stopByID[id]; dup {
			return fmt.Errorf("duplicate stop_id %q", id)
		}
		lat, _ := strconv.ParseFloat(r.get("stop_lat"), 64)
		lon, _ := strconv.ParseFloat(r.get("stop_lon"), 64)
		name := r.get("stop_name")
		if name == "" {
			name = id
		}
		i := int32(len(n.Stops))
		n.Stops = append(n.Stops, Stop{ID: id, Name: name, Lat: lat, Lon: lon})
		n.stopByID[id] = i
		key := strings.ToLower(name)
		n.nameIdx[key] = append(n.nameIdx[key], i)
		return nil
	})
}

func (n *Network) readRoutes(dir string) error {
	return readTable(dir, "routes.txt", true, []string{"route_id"}, func(r row) error {
		id := r.get("route_id")
		n.routeIdx[id] = int32(len(n.Routes))
		n.Routes = append(n.Routes, Route{
			ID:        id,
			ShortName: r.get("route_short_name"),
			LongName:  r.get("route_long_name"),
		})
		return nil
	})
}

func (n *Network) readCalendar(dir string) error {
	err := readTable(dir, "calendar.txt", false, []string{"service_id", "start_date", "end_date"}, func(r row) error {
		start, err := parseDate(r.get("start_date"))
		if err != nil {
			return err
		}
		end, err := parseDate(r.get("end_date"))
		if err != nil {
			return err
		}
		s := &n.services[n.serviceIndex(r.get("service_id"))]
		s.start, s.end = start, end
		for wd, col := range dayCols {
			s.days[wd] = r.get(col) == "1"
		}
		return nil
	})
	if err != nil {
		return err
	}
	return readTable(dir, "calendar_dates.txt", false, []string{"service_id", "date", "exception_type"}, func(r row) error {
		d, err := parseDate(r.get("date"))
		if err != nil {
			return err
		}
		s := &n.services[n.serviceIndex(r.get("service_id"))]
		switch r.get("exception_type") {
		case "1":
			if s.added == nil {
				s.added = map[int]bool{}
			}
			s.added[d] = true
		case "2":
			if s.removed == nil {
				s.removed = map[int]bool{}
			}
			s.removed[d] = true
		default:
			return fmt.Errorf("bad exception_type %q", r.get("exception_type"))
		}
		return nil
	})
}

func (n *Network) readTrips(dir string) ([]tripDef, map[string]int, error) {
	var defs []tripDef
	idx := map[string]int{}
	err := readTable(dir, "trips.txt", true, []string{"trip_id", "route_id", "service_id"}, func(r row) error {
		id := r.get("trip_id")
		if _, dup := idx[id]; dup {
			return fmt.Errorf("duplicate trip_id %q", id)
		}
		route, ok := n.routeIdx[r.get("route_id")]
		if !ok {
			route = -1
			n.warn("trip references unknown route")
		}
		idx[id] = len(defs)
		defs = append(defs, tripDef{
			id:       id,
			route:    route,
			service:  n.serviceIndex(r.get("service_id")),
			headsign: r.get("trip_headsign"),
		})
		return nil
	})
	return defs, idx, err
}

func (n *Network) readStopTimes(dir string, defs []tripDef, idx map[string]int) error {
	err := readTable(dir, "stop_times.txt", true, []string{"trip_id", "stop_id", "stop_sequence"}, func(r row) error {
		ti, ok := idx[r.get("trip_id")]
		if !ok {
			n.warn("stop_times row for unknown trip")
			return nil
		}
		si, ok := n.stopByID[r.get("stop_id")]
		if !ok {
			n.warn("stop_times row for unknown stop")
			return nil
		}
		seq, err := strconv.Atoi(r.get("stop_sequence"))
		if err != nil {
			return fmt.Errorf("bad stop_sequence %q", r.get("stop_sequence"))
		}
		arr, err := parseClock(r.get("arrival_time"))
		if err != nil {
			return err
		}
		dep, err := parseClock(r.get("departure_time"))
		if err != nil {
			return err
		}
		defs[ti].rows = append(defs[ti].rows, stopRow{seq: seq, stop: si, arr: arr, dep: dep})
		return nil
	})
	if err != nil {
		return err
	}
	for i := range defs {
		defs[i].valid = defs[i].finish()
		if !defs[i].valid {
			n.warn("trip without usable stop times skipped")
		}
	}
	return nil
}

// finish orders the stop rows and fills in missing times. It returns false if
// the trip has fewer than two stops or times that cannot be determined.
func (d *tripDef) finish() bool {
	rows := d.rows
	d.rows = nil
	if len(rows) < 2 {
		return false
	}
	sort.SliceStable(rows, func(i, j int) bool { return rows[i].seq < rows[j].seq })
	k := len(rows)
	d.stops = make([]int32, k)
	d.arr = make([]int, k)
	d.dep = make([]int, k)
	for i, r := range rows {
		d.stops[i], d.arr[i], d.dep[i] = r.stop, r.arr, r.dep
	}
	return fillTimes(d.arr, d.dep)
}

// fillTimes sets a missing arrival or departure from the other one, then
// linearly interpolates stops that have no times at all between the nearest
// timed stops. It returns false if a missing time cannot be interpolated.
func fillTimes(arr, dep []int) bool {
	k := len(arr)
	for i := 0; i < k; i++ {
		if arr[i] == noTime {
			arr[i] = dep[i]
		}
		if dep[i] == noTime {
			dep[i] = arr[i]
		}
	}
	prev := -1
	for i := 0; i < k; i++ {
		if arr[i] == noTime {
			continue
		}
		if prev >= 0 {
			for j := prev + 1; j < i; j++ {
				v := arr[prev] + (arr[i]-arr[prev])*(j-prev)/(i-prev)
				arr[j], dep[j] = v, v
			}
		}
		prev = i
	}
	for i := 0; i < k; i++ {
		if arr[i] == noTime || dep[i] == noTime {
			return false
		}
	}
	return true
}

func (n *Network) readFrequencies(dir string, idx map[string]int) ([]freqDef, error) {
	var out []freqDef
	err := readTable(dir, "frequencies.txt", false, []string{"trip_id", "start_time", "end_time", "headway_secs"}, func(r row) error {
		ti, ok := idx[r.get("trip_id")]
		if !ok {
			n.warn("frequencies row for unknown trip")
			return nil
		}
		st, err := parseClock(r.get("start_time"))
		if err != nil || st == noTime {
			return fmt.Errorf("bad start_time %q", r.get("start_time"))
		}
		en, err := parseClock(r.get("end_time"))
		if err != nil || en == noTime {
			return fmt.Errorf("bad end_time %q", r.get("end_time"))
		}
		hw, err := strconv.Atoi(r.get("headway_secs"))
		if err != nil {
			return fmt.Errorf("bad headway_secs %q", r.get("headway_secs"))
		}
		if hw <= 0 {
			n.warn("frequencies row with non-positive headway skipped")
			return nil
		}
		out = append(out, freqDef{def: ti, start: st, end: en, headway: hw})
		return nil
	})
	return out, err
}

// buildRuns turns every usable trip into vehicle runs. A trip listed in
// frequencies.txt is a template: it is expanded into one run per headway step
// instead of running once at its own times.
func (n *Network) buildRuns(defs []tripDef, freqs []freqDef) {
	hasFreq := make([]bool, len(defs))
	for _, f := range freqs {
		hasFreq[f.def] = true
	}
	for i := range defs {
		if defs[i].valid && !hasFreq[i] {
			n.addRun(&defs[i], 0)
		}
	}
	for _, f := range freqs {
		d := &defs[f.def]
		if !d.valid {
			continue
		}
		for t := f.start; t < f.end; t += f.headway {
			n.addRun(d, t-d.dep[0])
		}
	}
}

func (n *Network) addRun(d *tripDef, shift int) {
	ti := int32(len(n.trips))
	n.trips = append(n.trips, trip{id: d.id, route: d.route, service: d.service, headsign: d.headsign})
	for i := 0; i+1 < len(d.stops); i++ {
		n.conns = append(n.conns, conn{
			from:    d.stops[i],
			to:      d.stops[i+1],
			dep:     int32(d.dep[i] + shift),
			arr:     int32(d.arr[i+1] + shift),
			trip:    ti,
			service: d.service,
		})
	}
}

func hasCoords(s Stop) bool {
	return !(s.Lat == 0 && s.Lon == 0)
}

// equirect returns the distance in metres between two points (good for city scale).
func equirect(lat1, lon1, lat2, lon2 float64) float64 {
	const earthR = 6371000.0
	x := (lon2 - lon1) * math.Pi / 180 * math.Cos((lat1+lat2)/2*math.Pi/180)
	y := (lat2 - lat1) * math.Pi / 180
	return earthR * math.Hypot(x, y)
}

func walkSecs(metres, speed float64) int32 {
	s := int32(math.Ceil(metres / speed))
	if s < 1 {
		s = 1
	}
	return s
}

// buildFootpaths collects walking transfers from transfers.txt and, if enabled,
// from stop coordinates. Each directed pair keeps its shortest walking time.
func (n *Network) buildFootpaths(dir string, opt Options) error {
	type pair struct{ a, b int32 }
	edges := map[pair]int32{}
	put := func(a, b, secs int32) {
		if a == b {
			return
		}
		k := pair{a, b}
		if old, ok := edges[k]; !ok || secs < old {
			edges[k] = secs
		}
	}
	err := readTable(dir, "transfers.txt", false, []string{"from_stop_id", "to_stop_id"}, func(r row) error {
		a, ok1 := n.stopByID[r.get("from_stop_id")]
		b, ok2 := n.stopByID[r.get("to_stop_id")]
		if !ok1 || !ok2 {
			n.warn("transfers.txt row for unknown stop")
			return nil
		}
		if r.get("transfer_type") == "3" {
			return nil // transfer not possible
		}
		if mt := r.get("min_transfer_time"); mt != "" {
			secs, err := strconv.Atoi(mt)
			if err != nil || secs < 0 {
				return fmt.Errorf("bad min_transfer_time %q", mt)
			}
			put(a, b, int32(secs))
			return nil
		}
		if hasCoords(n.Stops[a]) && hasCoords(n.Stops[b]) {
			sa, sb := n.Stops[a], n.Stops[b]
			d := equirect(sa.Lat, sa.Lon, sb.Lat, sb.Lon)
			put(a, b, walkSecs(d, opt.WalkSpeedMPS))
		}
		return nil
	})
	if err != nil {
		return err
	}
	if opt.WalkRadiusM > 0 {
		n.radiusEdges(opt, put)
	}
	n.foot = make([][]footEdge, len(n.Stops))
	for k, secs := range edges {
		n.foot[k.a] = append(n.foot[k.a], footEdge{to: k.b, secs: secs})
	}
	for i := range n.foot {
		f := n.foot[i]
		sort.Slice(f, func(x, y int) bool { return f[x].to < f[y].to })
	}
	return nil
}

// radiusEdges links every pair of stops within the walking radius using a
// grid, so the cost is near-linear in the number of stops.
func (n *Network) radiusEdges(opt Options, put func(a, b, secs int32)) {
	r := opt.WalkRadiusM
	maxLat := 0.0
	for _, s := range n.Stops {
		if hasCoords(s) && math.Abs(s.Lat) > maxLat {
			maxLat = math.Abs(s.Lat)
		}
	}
	if maxLat > 85 {
		maxLat = 85
	}
	dLat := r / 111320.0
	dLon := r / (111320.0 * math.Cos(maxLat*math.Pi/180))
	type cell struct{ x, y int64 }
	cellOf := func(s Stop) cell {
		return cell{int64(math.Floor(s.Lat / dLat)), int64(math.Floor(s.Lon / dLon))}
	}
	grid := map[cell][]int32{}
	for i, s := range n.Stops {
		if hasCoords(s) {
			c := cellOf(s)
			grid[c] = append(grid[c], int32(i))
		}
	}
	for i, s := range n.Stops {
		if !hasCoords(s) {
			continue
		}
		c := cellOf(s)
		for dx := int64(-1); dx <= 1; dx++ {
			for dy := int64(-1); dy <= 1; dy++ {
				for _, j := range grid[cell{c.x + dx, c.y + dy}] {
					if int(j) == i {
						continue
					}
					o := n.Stops[j]
					if d := equirect(s.Lat, s.Lon, o.Lat, o.Lon); d <= r {
						put(int32(i), j, walkSecs(d, opt.WalkSpeedMPS))
					}
				}
			}
		}
	}
}
