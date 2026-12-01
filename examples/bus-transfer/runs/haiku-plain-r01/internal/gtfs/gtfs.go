// Package gtfs loads a GTFS feed (a folder of CSV files) into a network.
//
// Read: stops.txt, trips.txt, stop_times.txt (required); routes.txt,
// calendar.txt, calendar_dates.txt, frequencies.txt, transfers.txt (optional).
// Frequency-based trips are expanded into one trip per departure.
package gtfs

import (
	"cmp"
	"encoding/csv"
	"errors"
	"fmt"
	"io"
	"os"
	"path/filepath"
	"slices"
	"strconv"
	"strings"

	"busplan/internal/network"
)

// Options control walking between stops, which GTFS does not describe
// except through transfers.txt.
type Options struct {
	// MaxWalkMeters: stops closer than this (straight line) are linked by
	// footpaths, and this also caps the total walk between two bus legs.
	// Zero disables geographic walking; transfers.txt is still used.
	MaxWalkMeters float64
	// WalkSpeedMps: walking speed used to turn distances into times.
	WalkSpeedMps float64
}

// DefaultOptions: 400 m walks at 1.2 m/s (about 5.5 minutes).
func DefaultOptions() Options {
	return Options{MaxWalkMeters: 400, WalkSpeedMps: 1.2}
}

// Report lists problems found while loading. Malformed rows are skipped rather
// than failing the whole load, so big feeds with a few bad rows still work.
type Report struct {
	Warnings []string
	Skipped  int // total number of skipped rows or trips
}

func (r *Report) warnf(format string, args ...any) {
	r.Skipped++
	if len(r.Warnings) < 50 {
		r.Warnings = append(r.Warnings, fmt.Sprintf(format, args...))
	}
}

// Load reads the GTFS feed in dir and returns the search-ready network.
func Load(dir string, opt Options) (*network.Network, *Report, error) {
	if opt.WalkSpeedMps <= 0 {
		opt.WalkSpeedMps = DefaultOptions().WalkSpeedMps
	}
	rep := &Report{}
	b := network.NewBuilder()

	// stops.txt
	stops, err := openTable(dir, "stops.txt", true)
	if err != nil {
		return nil, nil, err
	}
	cID, cName := stops.col("stop_id"), stops.col("stop_name")
	cLat, cLon := stops.col("stop_lat"), stops.col("stop_lon")
	if err := stops.each(func() error {
		id := stops.val(cID)
		if id == "" {
			rep.warnf("stops.txt: row without stop_id")
			return nil
		}
		lat, e1 := strconv.ParseFloat(stops.val(cLat), 64)
		lon, e2 := strconv.ParseFloat(stops.val(cLon), 64)
		if e1 != nil || e2 != nil {
			rep.warnf("stop %q: missing coordinates", id)
		}
		if _, err := b.AddStop(id, stops.val(cName), lat, lon); err != nil {
			rep.warnf("%v", err)
		}
		return nil
	}); err != nil {
		return nil, nil, fmt.Errorf("stops.txt: %w", err)
	}
	stops.close()

	// routes.txt (optional): route_id -> display name.
	routeName := map[string]string{}
	if t, err := openTable(dir, "routes.txt", false); err != nil {
		return nil, nil, err
	} else if t != nil {
		cr, cs, cl := t.col("route_id"), t.col("route_short_name"), t.col("route_long_name")
		if err := t.each(func() error {
			name := t.val(cs)
			if name == "" {
				name = t.val(cl)
			}
			routeName[t.val(cr)] = name
			return nil
		}); err != nil {
			return nil, nil, fmt.Errorf("routes.txt: %w", err)
		}
		t.close()
	}

	// calendar.txt and calendar_dates.txt (optional) -> services.
	svcs := map[string]*network.Service{}
	getSvc := func(id string) *network.Service {
		if s, ok := svcs[id]; ok {
			return s
		}
		s := &network.Service{ID: id, Added: map[int]bool{}, Removed: map[int]bool{}}
		svcs[id] = s
		return s
	}
	if t, err := openTable(dir, "calendar.txt", false); err != nil {
		return nil, nil, err
	} else if t != nil {
		cs := t.col("service_id")
		days := []string{"sunday", "monday", "tuesday", "wednesday", "thursday", "friday", "saturday"}
		dCols := make([]int, len(days))
		for i, d := range days {
			dCols[i] = t.col(d)
		}
		cFrom, cTo := t.col("start_date"), t.col("end_date")
		if err := t.each(func() error {
			s := getSvc(t.val(cs))
			for wd, c := range dCols {
				s.Weekdays[wd] = t.val(c) == "1"
			}
			s.From, _ = strconv.Atoi(t.val(cFrom))
			s.To, _ = strconv.Atoi(t.val(cTo))
			return nil
		}); err != nil {
			return nil, nil, fmt.Errorf("calendar.txt: %w", err)
		}
		t.close()
	}
	if t, err := openTable(dir, "calendar_dates.txt", false); err != nil {
		return nil, nil, err
	} else if t != nil {
		cs, cd, ce := t.col("service_id"), t.col("date"), t.col("exception_type")
		if err := t.each(func() error {
			s := getSvc(t.val(cs))
			d, err := strconv.Atoi(t.val(cd))
			if err != nil {
				rep.warnf("calendar_dates.txt: bad date %q", t.val(cd))
				return nil
			}
			switch t.val(ce) {
			case "1":
				s.Added[d] = true
			case "2":
				s.Removed[d] = true
			}
			return nil
		}); err != nil {
			return nil, nil, fmt.Errorf("calendar_dates.txt: %w", err)
		}
		t.close()
	}
	for _, s := range svcs {
		b.SetService(*s)
	}

	// trips.txt (required).
	type tripRec struct{ id, route, service string }
	var trips []tripRec
	tripIdx := map[string]int{}
	tt, err := openTable(dir, "trips.txt", true)
	if err != nil {
		return nil, nil, err
	}
	cTrip, cRoute, cSvc := tt.col("trip_id"), tt.col("route_id"), tt.col("service_id")
	if err := tt.each(func() error {
		id := tt.val(cTrip)
		if _, dup := tripIdx[id]; dup {
			rep.warnf("trips.txt: duplicate trip_id %q", id)
			return nil
		}
		tripIdx[id] = len(trips)
		trips = append(trips, tripRec{id: id, route: tt.val(cRoute), service: tt.val(cSvc)})
		return nil
	}); err != nil {
		return nil, nil, fmt.Errorf("trips.txt: %w", err)
	}
	tt.close()

	// frequencies.txt (optional): trip_id -> headway windows.
	type freq struct{ start, end, headway int32 }
	freqs := map[int][]freq{}
	if t, err := openTable(dir, "frequencies.txt", false); err != nil {
		return nil, nil, err
	} else if t != nil {
		cT, cS, cE, cH := t.col("trip_id"), t.col("start_time"), t.col("end_time"), t.col("headway_secs")
		if err := t.each(func() error {
			ti, ok := tripIdx[t.val(cT)]
			s, ok1 := parseTime(t.val(cS))
			e, ok2 := parseTime(t.val(cE))
			h, err := strconv.Atoi(t.val(cH))
			if !ok || !ok1 || !ok2 || err != nil || h <= 0 {
				rep.warnf("frequencies.txt: bad row for trip %q", t.val(cT))
				return nil
			}
			freqs[ti] = append(freqs[ti], freq{s, e, int32(h)})
			return nil
		}); err != nil {
			return nil, nil, fmt.Errorf("frequencies.txt: %w", err)
		}
		t.close()
	}

	// stop_times.txt (required): collect rows, then group them by trip.
	type row struct{ trip, seq, stop, arr, dep int32 }
	st, err := openTable(dir, "stop_times.txt", true)
	if err != nil {
		return nil, nil, err
	}
	cTrip, cArr, cDep := st.col("trip_id"), st.col("arrival_time"), st.col("departure_time")
	cStop, cSeq := st.col("stop_id"), st.col("stop_sequence")
	var rows []row
	if err := st.each(func() error {
		ti, ok := tripIdx[st.val(cTrip)]
		if !ok {
			rep.warnf("stop_times.txt: unknown trip %q", st.val(cTrip))
			return nil
		}
		si, ok := b.StopIndex(st.val(cStop))
		if !ok {
			rep.warnf("stop_times.txt: unknown stop %q", st.val(cStop))
			return nil
		}
		seq, err := strconv.Atoi(st.val(cSeq))
		if err != nil {
			rep.warnf("stop_times.txt: bad stop_sequence for trip %q", st.val(cTrip))
			return nil
		}
		arr, okA := parseTime(st.val(cArr))
		dep, okD := parseTime(st.val(cDep))
		if !okA {
			arr = -1
		}
		if !okD {
			dep = -1
		}
		rows = append(rows, row{int32(ti), int32(seq), si, arr, dep})
		return nil
	}); err != nil {
		return nil, nil, fmt.Errorf("stop_times.txt: %w", err)
	}
	st.close()
	slices.SortFunc(rows, func(x, y row) int {
		if c := cmp.Compare(x.trip, y.trip); c != 0 {
			return c
		}
		return cmp.Compare(x.seq, y.seq)
	})

	for lo := 0; lo < len(rows); {
		hi := lo
		for hi < len(rows) && rows[hi].trip == rows[lo].trip {
			hi++
		}
		ti := int(rows[lo].trip)
		rec := trips[ti]
		times := make([]network.StopTime, hi-lo)
		for i, r := range rows[lo:hi] {
			times[i] = network.StopTime{Stop: r.stop, Arr: r.arr, Dep: r.dep}
		}
		lo = hi
		if !fillTimes(times) {
			rep.warnf("trip %q: first or last stop has no time, trip skipped", rec.id)
			continue
		}
		if fs, ok := freqs[ti]; ok {
			// Each frequency window produces one run per headway step.
			base := times[0].Dep
			for _, f := range fs {
				for t := f.start; t < f.end; t += f.headway {
					shift := t - base
					inst := make([]network.StopTime, len(times))
					for i, s := range times {
						inst[i] = network.StopTime{Stop: s.Stop, Arr: s.Arr + shift, Dep: s.Dep + shift}
					}
					id := fmt.Sprintf("%s@%d", rec.id, t)
					if err := b.AddTrip(id, routeName[rec.route], rec.service, inst); err != nil {
						rep.warnf("%v", err)
					}
				}
			}
			continue
		}
		if err := b.AddTrip(rec.id, routeName[rec.route], rec.service, times); err != nil {
			rep.warnf("%v", err)
		}
	}

	// transfers.txt (optional): explicit walking links between stops.
	if t, err := openTable(dir, "transfers.txt", false); err != nil {
		return nil, nil, err
	} else if t != nil {
		cFrom, cTo := t.col("from_stop_id"), t.col("to_stop_id")
		cType, cMin := t.col("transfer_type"), t.col("min_transfer_time")
		if err := t.each(func() error {
			if t.val(cType) == "3" {
				return nil // transfer not possible
			}
			a, ok1 := b.StopIndex(t.val(cFrom))
			c, ok2 := b.StopIndex(t.val(cTo))
			if !ok1 || !ok2 {
				rep.warnf("transfers.txt: unknown stop")
				return nil
			}
			secs, err := strconv.Atoi(t.val(cMin))
			if err != nil {
				// No explicit time: walk the straight-line distance.
				secs = -1
			}
			if secs < 0 {
				secs = int(network.WalkSecs(stopDistance(b, a, c), opt.WalkSpeedMps))
			}
			b.AddFootpath(a, c, int32(secs))
			return nil
		}); err != nil {
			return nil, nil, fmt.Errorf("transfers.txt: %w", err)
		}
		t.close()
	}

	if opt.MaxWalkMeters > 0 {
		b.AddGeoFootpaths(opt.MaxWalkMeters, opt.WalkSpeedMps)
		b.SetMaxWalk(network.WalkSecs(opt.MaxWalkMeters, opt.WalkSpeedMps))
	}
	return b.Build(), rep, nil
}

// stopDistance returns the straight-line distance in metres between two stops.
func stopDistance(b *network.Builder, a, c int32) float64 {
	pa, pc := b.StopPos(a), b.StopPos(c)
	return network.HaversineMeters(pa[0], pa[1], pc[0], pc[1])
}

// fillTimes completes missing arrival/departure times by linear interpolation
// between the nearest known times. It reports false if the first or last stop
// has no time, which makes the trip unusable.
func fillTimes(st []network.StopTime) bool {
	n := len(st)
	if n < 2 {
		return true
	}
	if (st[0].Dep < 0 && st[0].Arr < 0) || (st[n-1].Arr < 0 && st[n-1].Dep < 0) {
		return false
	}
	known := func(i int) bool { return st[i].Arr >= 0 || st[i].Dep >= 0 }
	fix := func(i int) {
		if st[i].Arr < 0 {
			st[i].Arr = st[i].Dep
		}
		if st[i].Dep < 0 {
			st[i].Dep = st[i].Arr
		}
	}
	pIdx := 0
	fix(0)
	pTime := st[0].Dep
	for i := 1; i < n; i++ {
		if known(i) {
			fix(i)
			pIdx, pTime = i, st[i].Dep
			continue
		}
		j := i
		for !known(j) {
			j++ // the last stop is known, so this stops
		}
		target := st[j].Arr
		t := pTime + (target-pTime)*int32(i-pIdx)/int32(j-pIdx)
		st[i].Arr, st[i].Dep = t, t
	}
	return true
}

// parseTime reads GTFS "H:MM:SS" (hours may exceed 23).
func parseTime(s string) (int32, bool) {
	parts := strings.Split(strings.TrimSpace(s), ":")
	if len(parts) != 3 {
		return 0, false
	}
	var v [3]int
	for i, p := range parts {
		n, err := strconv.Atoi(p)
		if err != nil || n < 0 {
			return 0, false
		}
		v[i] = n
	}
	return int32(v[0]*3600 + v[1]*60 + v[2]), true
}

// table is a streaming CSV reader that resolves columns by header name.
type table struct {
	name string
	f    *os.File
	r    *csv.Reader
	idx  map[string]int
	rec  []string
}

// openTable opens dir/name. A missing optional file returns (nil, nil).
func openTable(dir, name string, required bool) (*table, error) {
	f, err := os.Open(filepath.Join(dir, name))
	if err != nil {
		if errors.Is(err, os.ErrNotExist) && !required {
			return nil, nil
		}
		return nil, fmt.Errorf("%s: %w", name, err)
	}
	r := csv.NewReader(f)
	r.ReuseRecord = true
	r.FieldsPerRecord = -1
	r.LazyQuotes = true
	header, err := r.Read()
	if err != nil {
		f.Close()
		return nil, fmt.Errorf("%s: reading header: %w", name, err)
	}
	t := &table{name: name, f: f, r: r, idx: map[string]int{}}
	for i, h := range header {
		h = strings.TrimSpace(strings.TrimPrefix(h, "\uFEFF"))
		t.idx[h] = i
	}
	return t, nil
}

// col returns the column index of name, or -1 if the file lacks it.
func (t *table) col(name string) int {
	if i, ok := t.idx[name]; ok {
		return i
	}
	return -1
}

// val returns the trimmed value in column i of the current row.
func (t *table) val(i int) string {
	if i < 0 || i >= len(t.rec) {
		return ""
	}
	return strings.TrimSpace(t.rec[i])
}

// each calls fn for every data row.
func (t *table) each(fn func() error) error {
	for {
		rec, err := t.r.Read()
		if err == io.EOF {
			return nil
		}
		if err != nil {
			return err
		}
		t.rec = rec
		if err := fn(); err != nil {
			return err
		}
	}
}

func (t *table) close() { t.f.Close() }
