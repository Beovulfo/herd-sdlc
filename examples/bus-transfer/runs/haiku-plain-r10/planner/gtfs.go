package planner

import (
	"bufio"
	"encoding/csv"
	"errors"
	"fmt"
	"io"
	"math"
	"os"
	"path/filepath"
	"slices"
	"strconv"
	"strings"
)

// BuildOptions controls the walking links between nearby stops.
type BuildOptions struct {
	MaxWalkMeters float64 // stops closer than this get a footpath (0 disables walking)
	WalkSpeed     float64 // metres per second
}

// DefaultBuildOptions links stops within 400 m, walking at 1.2 m/s.
func DefaultBuildOptions() BuildOptions {
	return BuildOptions{MaxWalkMeters: 400, WalkSpeed: 1.2}
}

// LoadReport lists what was loaded and which data was skipped.
type LoadReport struct {
	Stops, Routes, Trips, Services, Connections int
	SkippedTrips                                int
	Warnings                                    []string // first few data problems
}

const maxWarnings = 20

// byteOrderMark may precede the header line of a UTF-8 CSV file.
var byteOrderMark = string(rune(0xFEFF))

func (r *LoadReport) warnf(format string, a ...any) {
	if len(r.Warnings) < maxWarnings {
		r.Warnings = append(r.Warnings, fmt.Sprintf(format, a...))
	}
}

// LoadGTFS reads a GTFS feed directory (stops, routes, trips, stop_times,
// calendar, calendar_dates) and builds a Network. Trips with unusable data
// are skipped and reported in the LoadReport rather than failing the load.
func LoadGTFS(dir string, opt BuildOptions) (*Network, *LoadReport, error) {
	n := &Network{
		stopIdx:     map[string]int32{},
		exceptions:  map[exKey]bool{},
		activeCache: map[Day][]bool{},
	}
	rep := &LoadReport{}
	if err := n.readStops(dir); err != nil {
		return nil, nil, err
	}
	routeIdx, err := n.readRoutes(dir)
	if err != nil {
		return nil, nil, err
	}
	svcIdx, err := n.readServices(dir, rep)
	if err != nil {
		return nil, nil, err
	}
	tripIdx, err := n.readTrips(dir, routeIdx, svcIdx, rep)
	if err != nil {
		return nil, nil, err
	}
	rows, broken, err := n.readStopTimes(dir, tripIdx, rep)
	if err != nil {
		return nil, nil, err
	}
	n.buildConnections(rows, broken, rep)
	n.buildFootpaths(opt)
	n.buildComponents()

	rep.Stops, rep.Routes, rep.Trips = len(n.Stops), len(n.Routes), len(n.trips)
	rep.Services, rep.Connections = len(n.services), len(n.conns)
	return n, rep, nil
}

// ---- CSV helpers ----

type csvFile struct {
	name string
	file *os.File
	r    *csv.Reader
	cols map[string]int
}

func openCSV(dir, name string) (*csvFile, error) {
	f, err := os.Open(filepath.Join(dir, name))
	if err != nil {
		return nil, err
	}
	r := csv.NewReader(bufio.NewReaderSize(f, 1<<20))
	r.FieldsPerRecord = -1
	r.ReuseRecord = true
	r.LazyQuotes = true
	header, err := r.Read()
	if err != nil {
		f.Close()
		return nil, fmt.Errorf("%s: reading header: %w", name, err)
	}
	cols := make(map[string]int, len(header))
	for i, h := range header {
		cols[strings.TrimSpace(strings.TrimPrefix(h, byteOrderMark))] = i
	}
	return &csvFile{name: name, file: f, r: r, cols: cols}, nil
}

// openOptionalCSV returns nil, nil when the file does not exist.
func openOptionalCSV(dir, name string) (*csvFile, error) {
	c, err := openCSV(dir, name)
	if errors.Is(err, os.ErrNotExist) {
		return nil, nil
	}
	return c, err
}

func (c *csvFile) col(name string) int {
	if i, ok := c.cols[name]; ok {
		return i
	}
	return -1
}

func (c *csvFile) require(names ...string) error {
	for _, n := range names {
		if _, ok := c.cols[n]; !ok {
			return fmt.Errorf("%s: missing column %q", c.name, n)
		}
	}
	return nil
}

func (c *csvFile) each(fn func(row []string) error) error {
	for {
		row, err := c.r.Read()
		if err == io.EOF {
			return nil
		}
		if err != nil {
			return fmt.Errorf("%s: %w", c.name, err)
		}
		if err := fn(row); err != nil {
			return err
		}
	}
}

func (c *csvFile) close() { c.file.Close() }

func field(row []string, i int) string {
	if i < 0 || i >= len(row) {
		return ""
	}
	return strings.TrimSpace(row[i])
}

// ---- readers ----

func (n *Network) readStops(dir string) error {
	f, err := openCSV(dir, "stops.txt")
	if err != nil {
		return err
	}
	defer f.close()
	if err := f.require("stop_id", "stop_name", "stop_lat", "stop_lon"); err != nil {
		return err
	}
	iID, iName := f.col("stop_id"), f.col("stop_name")
	iLat, iLon := f.col("stop_lat"), f.col("stop_lon")
	return f.each(func(row []string) error {
		id := field(row, iID)
		if id == "" {
			return nil
		}
		if _, dup := n.stopIdx[id]; dup {
			return nil
		}
		lat, _ := strconv.ParseFloat(field(row, iLat), 64)
		lon, _ := strconv.ParseFloat(field(row, iLon), 64)
		n.stopIdx[id] = int32(len(n.Stops))
		n.Stops = append(n.Stops, Stop{ID: id, Name: field(row, iName), Lat: lat, Lon: lon})
		return nil
	})
}

func (n *Network) readRoutes(dir string) (map[string]int32, error) {
	f, err := openCSV(dir, "routes.txt")
	if err != nil {
		return nil, err
	}
	defer f.close()
	if err := f.require("route_id"); err != nil {
		return nil, err
	}
	iID, iShort, iLong := f.col("route_id"), f.col("route_short_name"), f.col("route_long_name")
	idx := map[string]int32{}
	err = f.each(func(row []string) error {
		id := field(row, iID)
		if _, dup := idx[id]; dup {
			return nil
		}
		name := field(row, iShort)
		if name == "" {
			name = field(row, iLong)
		}
		if name == "" {
			name = id
		}
		idx[id] = int32(len(n.Routes))
		n.Routes = append(n.Routes, name)
		return nil
	})
	return idx, err
}

func (n *Network) readServices(dir string, rep *LoadReport) (map[string]int32, error) {
	idx := map[string]int32{}
	get := func(id string) int32 {
		if i, ok := idx[id]; ok {
			return i
		}
		i := int32(len(n.services))
		idx[id] = i
		n.services = append(n.services, service{ID: id})
		return i
	}

	cal, err := openOptionalCSV(dir, "calendar.txt")
	if err != nil {
		return nil, err
	}
	if cal != nil {
		dayCols := [7]string{"sunday", "monday", "tuesday", "wednesday", "thursday", "friday", "saturday"}
		if err := cal.require(append([]string{"service_id", "start_date", "end_date"}, dayCols[:]...)...); err != nil {
			cal.close()
			return nil, err
		}
		iSvc, iStart, iEnd := cal.col("service_id"), cal.col("start_date"), cal.col("end_date")
		var iDay [7]int
		for d, name := range dayCols {
			iDay[d] = cal.col(name)
		}
		err = cal.each(func(row []string) error {
			start, e1 := ParseDate(field(row, iStart))
			end, e2 := ParseDate(field(row, iEnd))
			if e1 != nil || e2 != nil {
				rep.warnf("calendar.txt: bad dates for service %q", field(row, iSvc))
				return nil
			}
			s := &n.services[get(field(row, iSvc))]
			s.HasCalendar = true
			s.Start, s.End = start, end
			for d := range iDay {
				s.Weekdays[d] = field(row, iDay[d]) == "1"
			}
			return nil
		})
		cal.close()
		if err != nil {
			return nil, err
		}
	}

	cd, err := openOptionalCSV(dir, "calendar_dates.txt")
	if err != nil {
		return nil, err
	}
	if cd != nil {
		if err := cd.require("service_id", "date", "exception_type"); err != nil {
			cd.close()
			return nil, err
		}
		iSvc, iDate, iType := cd.col("service_id"), cd.col("date"), cd.col("exception_type")
		err = cd.each(func(row []string) error {
			day, err := ParseDate(field(row, iDate))
			if err != nil {
				rep.warnf("calendar_dates.txt: %v", err)
				return nil
			}
			key := exKey{get(field(row, iSvc)), day}
			switch field(row, iType) {
			case "1":
				n.exceptions[key] = true
			case "2":
				n.exceptions[key] = false
			default:
				rep.warnf("calendar_dates.txt: bad exception_type for service %q", field(row, iSvc))
			}
			return nil
		})
		cd.close()
		if err != nil {
			return nil, err
		}
	}
	return idx, nil
}

func (n *Network) readTrips(dir string, routeIdx, svcIdx map[string]int32, rep *LoadReport) (map[string]int32, error) {
	f, err := openCSV(dir, "trips.txt")
	if err != nil {
		return nil, err
	}
	defer f.close()
	if err := f.require("trip_id", "route_id", "service_id"); err != nil {
		return nil, err
	}
	iTrip, iRoute, iSvc, iHead := f.col("trip_id"), f.col("route_id"), f.col("service_id"), f.col("trip_headsign")
	idx := map[string]int32{}
	err = f.each(func(row []string) error {
		id := field(row, iTrip)
		if _, dup := idx[id]; dup {
			rep.SkippedTrips++
			rep.warnf("trip %q listed twice", id)
			return nil
		}
		r, okR := routeIdx[field(row, iRoute)]
		s, okS := svcIdx[field(row, iSvc)]
		if !okR || !okS {
			rep.SkippedTrips++
			rep.warnf("trip %q: unknown route or service", id)
			return nil
		}
		idx[id] = int32(len(n.trips))
		n.trips = append(n.trips, tripInfo{ID: id, Headsign: field(row, iHead), Route: r, Service: s})
		return nil
	})
	return idx, err
}

// stopRow is one line of stop_times.txt, after parsing.
type stopRow struct {
	trip, seq, stop int32
	arr, dep        int32 // seconds; -1 when the feed leaves the time empty
	flags           uint8
}

func optTime(s string) (int32, bool) {
	if s == "" {
		return -1, true
	}
	v, err := ParseClock(s)
	return v, err == nil
}

func (n *Network) readStopTimes(dir string, tripIdx map[string]int32, rep *LoadReport) ([]stopRow, []bool, error) {
	f, err := openCSV(dir, "stop_times.txt")
	if err != nil {
		return nil, nil, err
	}
	defer f.close()
	if err := f.require("trip_id", "stop_id", "stop_sequence"); err != nil {
		return nil, nil, err
	}
	iTrip, iStop, iSeq := f.col("trip_id"), f.col("stop_id"), f.col("stop_sequence")
	iArr, iDep := f.col("arrival_time"), f.col("departure_time")
	iPick, iDrop := f.col("pickup_type"), f.col("drop_off_type")

	broken := make([]bool, len(n.trips))
	var rows []stopRow
	err = f.each(func(row []string) error {
		t, ok := tripIdx[field(row, iTrip)]
		if !ok {
			return nil // trip was skipped or is unknown
		}
		seq, err := strconv.Atoi(field(row, iSeq))
		if err != nil {
			broken[t] = true
			rep.warnf("trip %q: bad stop_sequence", n.trips[t].ID)
			return nil
		}
		stop, ok := n.stopIdx[field(row, iStop)]
		if !ok {
			broken[t] = true
			rep.warnf("trip %q: unknown stop %q", n.trips[t].ID, field(row, iStop))
			return nil
		}
		arr, okA := optTime(field(row, iArr))
		dep, okD := optTime(field(row, iDep))
		if !okA || !okD {
			broken[t] = true
			rep.warnf("trip %q: bad time", n.trips[t].ID)
			return nil
		}
		flags := flagBoard | flagAlight
		if field(row, iPick) == "1" {
			flags &^= flagBoard
		}
		if field(row, iDrop) == "1" {
			flags &^= flagAlight
		}
		rows = append(rows, stopRow{trip: t, seq: int32(seq), stop: stop, arr: arr, dep: dep, flags: flags})
		return nil
	})
	return rows, broken, err
}

// fillTimes completes missing arrival/departure times (interpolating where a
// whole stop has none) and checks that the trip's times never go backwards.
// It returns an empty string when the trip is usable.
func fillTimes(seg []stopRow, arrT, depT *[]int32) string {
	m := len(seg)
	a, d := (*arrT)[:0], (*depT)[:0]
	for j := 0; j < m; j++ {
		a = append(a, seg[j].arr)
		d = append(d, seg[j].dep)
	}
	*arrT, *depT = a, d
	for j := 0; j < m; j++ {
		if a[j] < 0 {
			a[j] = d[j]
		}
		if d[j] < 0 {
			d[j] = a[j]
		}
	}
	for j := 0; j < m; j++ {
		if a[j] >= 0 {
			continue
		}
		if j == 0 {
			return "first stop has no time"
		}
		i1 := j
		for i1 < m && a[i1] < 0 {
			i1++
		}
		if i1 == m {
			return "last stop has no time"
		}
		i0 := j - 1
		t0, t1 := int64(a[i0]), int64(a[i1])
		span := int64(i1 - i0)
		for k := j; k < i1; k++ {
			v := int32(t0 + (t1-t0)*int64(k-i0)/span)
			a[k], d[k] = v, v
		}
		j = i1
	}
	for j := 0; j < m; j++ {
		if d[j] < a[j] {
			return "departs before it arrives"
		}
		if j > 0 {
			if a[j] < d[j-1] {
				return "times go backwards"
			}
			if seg[j].seq == seg[j-1].seq {
				return "duplicate stop_sequence"
			}
		}
	}
	return ""
}

// buildConnections groups stop times by trip, validates each trip and emits one
// connection per pair of consecutive stops. Connections are sorted by departure time.
func (n *Network) buildConnections(rows []stopRow, broken []bool, rep *LoadReport) {
	nt := len(n.trips)
	start := make([]int, nt+1)
	for _, r := range rows {
		start[r.trip+1]++
	}
	for i := 1; i <= nt; i++ {
		start[i] += start[i-1]
	}
	sorted := make([]stopRow, len(rows))
	pos := make([]int, nt)
	copy(pos, start[:nt])
	for _, r := range rows {
		sorted[pos[r.trip]] = r
		pos[r.trip]++
	}

	n.used = make([]bool, len(n.Stops))
	var conns []Conn
	var arrT, depT []int32
	for t := 0; t < nt; t++ {
		seg := sorted[start[t]:start[t+1]]
		if broken[t] {
			rep.SkippedTrips++
			rep.warnf("trip %q skipped: bad stop_times", n.trips[t].ID)
			continue
		}
		if len(seg) < 2 {
			continue
		}
		slices.SortFunc(seg, func(a, b stopRow) int { return int(a.seq) - int(b.seq) })
		if msg := fillTimes(seg, &arrT, &depT); msg != "" {
			rep.SkippedTrips++
			rep.warnf("trip %q skipped: %s", n.trips[t].ID, msg)
			continue
		}
		for j := 0; j+1 < len(seg); j++ {
			conns = append(conns, Conn{
				From:  seg[j].stop,
				To:    seg[j+1].stop,
				Dep:   depT[j],
				Arr:   arrT[j+1],
				Trip:  int32(t),
				Flags: seg[j].flags&flagBoard | seg[j+1].flags&flagAlight,
			})
		}
		for j := range seg {
			n.used[seg[j].stop] = true
		}
	}
	slices.SortFunc(conns, func(a, b Conn) int { return int(a.Dep) - int(b.Dep) })
	n.conns = conns
}

// buildFootpaths links every pair of served stops within MaxWalkMeters of each other.
// A grid index keeps this near-linear in the number of stops.
func (n *Network) buildFootpaths(opt BuildOptions) {
	n.foot = make([][]footpath, len(n.Stops))
	if opt.MaxWalkMeters <= 0 || opt.WalkSpeed <= 0 {
		return
	}
	var sumLat, sumLon float64
	cnt := 0
	for i, s := range n.Stops {
		if n.used[i] {
			sumLat += s.Lat
			sumLon += s.Lon
			cnt++
		}
	}
	if cnt == 0 {
		return
	}
	// Equirectangular projection to metres around the network centre.
	lat0, lon0 := sumLat/float64(cnt), sumLon/float64(cnt)
	kx := 111320 * math.Cos(lat0*math.Pi/180)
	const ky = 110574.0
	xs := make([]float64, len(n.Stops))
	ys := make([]float64, len(n.Stops))
	R := opt.MaxWalkMeters
	cell := func(x, y float64) (int32, int32) {
		return int32(math.Floor(x / R)), int32(math.Floor(y / R))
	}
	key := func(cx, cy int32) uint64 { return uint64(uint32(cx))<<32 | uint64(uint32(cy)) }

	grid := make(map[uint64][]int32)
	for i, s := range n.Stops {
		if !n.used[i] {
			continue
		}
		xs[i] = (s.Lon - lon0) * kx
		ys[i] = (s.Lat - lat0) * ky
		cx, cy := cell(xs[i], ys[i])
		grid[key(cx, cy)] = append(grid[key(cx, cy)], int32(i))
	}
	for i := range n.Stops {
		if !n.used[i] {
			continue
		}
		cx, cy := cell(xs[i], ys[i])
		for dx := int32(-1); dx <= 1; dx++ {
			for dy := int32(-1); dy <= 1; dy++ {
				for _, j := range grid[key(cx+dx, cy+dy)] {
					if int(j) == i {
						continue
					}
					d := math.Hypot(xs[i]-xs[j], ys[i]-ys[j])
					if d <= R {
						n.foot[i] = append(n.foot[i], footpath{To: j, Dur: int32(math.Round(d / opt.WalkSpeed))})
					}
				}
			}
		}
	}
}

// buildComponents labels stops that are linked at all (by any trip or walk),
// ignoring timetables. Stops in different components can never be connected.
func (n *Network) buildComponents() {
	parent := make([]int32, len(n.Stops))
	for i := range parent {
		parent[i] = int32(i)
	}
	var find func(x int32) int32
	find = func(x int32) int32 {
		for parent[x] != x {
			parent[x] = parent[parent[x]]
			x = parent[x]
		}
		return x
	}
	union := func(a, b int32) {
		if ra, rb := find(a), find(b); ra != rb {
			parent[ra] = rb
		}
	}
	for _, c := range n.conns {
		union(c.From, c.To)
	}
	for i, fs := range n.foot {
		for _, f := range fs {
			union(int32(i), f.To)
		}
	}
	n.comp = make([]int32, len(parent))
	for i := range parent {
		n.comp[i] = find(int32(i))
	}
}
