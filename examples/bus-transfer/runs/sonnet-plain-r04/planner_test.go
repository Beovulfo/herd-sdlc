package main

import (
	"archive/zip"
	"errors"
	"fmt"
	"math/rand"
	"os"
	"path/filepath"
	"slices"
	"strings"
	"testing"
	"testing/fstest"
	"time"
)

func feed(files map[string]string) fstest.MapFS {
	m := fstest.MapFS{}
	for k, v := range files {
		m[k] = &fstest.MapFile{Data: []byte(v)}
	}
	return m
}

// ---- Randomised comparison with a deliberately simple solver ----

type simTrip struct {
	service            int
	stops              []int
	arr, dep           []int
	noBoard, noArrival []bool
}

type sim struct {
	stops  int
	trips  []simTrip
	walk   map[[2]int]int
	change []int // -1 = not allowed
	min    int
}

func clock(s int) string { return fmt.Sprintf("%02d:%02d:%02d", s/3600, s/60%60, s%60) }

func random(r *rand.Rand) (*sim, fstest.MapFS) {
	s := &sim{stops: 3 + r.Intn(8), walk: map[[2]int]int{}, min: 60 * r.Intn(5)}
	var stops, trips, times, transfers strings.Builder
	stops.WriteString("stop_id,stop_name\n")
	trips.WriteString("route_id,service_id,trip_id\n")
	times.WriteString("trip_id,stop_sequence,stop_id,arrival_time,departure_time,pickup_type,drop_off_type\n")
	transfers.WriteString("from_stop_id,to_stop_id,transfer_type,min_transfer_time\n")
	for i := range s.stops {
		fmt.Fprintf(&stops, "s%d,Stop %d\n", i, i)
		c := s.min
		switch r.Intn(8) {
		case 0:
			c = -1
			fmt.Fprintf(&transfers, "s%d,s%d,3,\n", i, i)
		case 1:
			v := r.Intn(600)
			c = max(v, s.min)
			fmt.Fprintf(&transfers, "s%d,s%d,2,%d\n", i, i, v)
		}
		s.change = append(s.change, c)
	}
	for range r.Intn(6) {
		a, b, v := r.Intn(s.stops), r.Intn(s.stops), r.Intn(900)
		if _, dup := s.walk[[2]int{a, b}]; a != b && !dup {
			s.walk[[2]int{a, b}] = v
			fmt.Fprintf(&transfers, "s%d,s%d,2,%d\n", a, b, v)
		}
	}
	id := 0
	for route := range 1 + r.Intn(5) {
		path := make([]int, 2+r.Intn(5))
		for i := range path {
			path[i] = r.Intn(s.stops) // repeats give loops
		}
		nb, na := make([]bool, len(path)), make([]bool, len(path))
		for i := range path {
			nb[i], na[i] = r.Intn(10) == 0, r.Intn(10) == 0
		}
		for range 1 + r.Intn(8) {
			t := simTrip{service: r.Intn(2), stops: path, noBoard: nb, noArrival: na}
			now := r.Intn(26 * 3600)
			if r.Intn(2) == 0 {
				now = 8*3600 + r.Intn(3600) // bunch trips so they overtake
			}
			for range path {
				t.arr = append(t.arr, now)
				now += 60 * r.Intn(3)
				t.dep = append(t.dep, now)
				now += r.Intn(1500)
			}
			fmt.Fprintf(&trips, "r%d,v%d,t%d\n", route, t.service, id)
			for i, x := range path {
				flag := func(b bool) int {
					if b {
						return 1
					}
					return 0
				}
				fmt.Fprintf(&times, "t%d,%d,s%d,%s,%s,%d,%d\n", id, i, x, clock(t.arr[i]), clock(t.dep[i]), flag(nb[i]), flag(na[i]))
			}
			s.trips = append(s.trips, t)
			id++
		}
	}
	var routes strings.Builder
	routes.WriteString("route_id\n")
	for i := range 5 {
		fmt.Fprintf(&routes, "r%d\n", i)
	}
	return s, feed(map[string]string{
		"agency.txt": "agency_timezone\nEurope/London\n",
		"stops.txt":  stops.String(), "routes.txt": routes.String(), "trips.txt": trips.String(),
		"stop_times.txt": times.String(), "transfers.txt": transfers.String(),
		// v0 runs daily, v1 only on the query date's neighbours.
		"calendar.txt": "service_id,monday,tuesday,wednesday,thursday,friday,saturday,sunday,start_date,end_date\n" +
			"v0,1,1,1,1,1,1,1,20260101,20261231\n",
		"calendar_dates.txt": "service_id,date,exception_type\nv1,20260328,1\nv1,20260330,1\n",
	})
}

func (s *sim) runs(service int, date string) bool {
	return service == 0 || date == "20260328" || date == "20260330"
}

// solve returns the earliest arrival (unix) and the fewest buses achieving it.
func (s *sim) solve(from, to int, start int64, loc *time.Location, day time.Time) (int64, int) {
	best, buses := never, 0
	ready := make([]int64, s.stops)
	for i := range ready {
		ready[i] = never
	}
	ready[from] = start
	for k, v := range s.walk {
		if k[0] == from {
			ready[k[1]] = min(ready[k[1]], start+int64(v))
		}
	}
	best = ready[to]
	for round := 1; round <= 40; round++ {
		arr := make([]int64, s.stops)
		for i := range arr {
			arr[i] = never
		}
		for off := -3; off <= 1; off++ {
			d := day.AddDate(0, 0, off)
			base := time.Date(d.Year(), d.Month(), d.Day(), 12, 0, 0, 0, loc).Unix() - 43200
			for _, t := range s.trips {
				if !s.runs(t.service, d.Format("20060102")) {
					continue
				}
				on := false
				for i, x := range t.stops {
					if on && !t.noArrival[i] {
						arr[x] = min(arr[x], base+int64(t.arr[i]))
					}
					if !t.noBoard[i] && ready[x] <= base+int64(t.dep[i]) {
						on = true
					}
				}
			}
		}
		next := slices.Clone(ready)
		for x, a := range arr {
			if a == never {
				continue
			}
			total := never
			if x == to {
				total = a
			}
			if s.change[x] >= 0 {
				next[x] = min(next[x], a+int64(s.change[x]))
			}
			for k, v := range s.walk {
				if k[0] == x {
					next[k[1]] = min(next[k[1]], a+int64(max(v, s.min)))
					if k[1] == to {
						total = min(total, a+int64(v))
					}
				}
			}
			if total < best {
				best, buses = total, round
			}
		}
		ready = next
	}
	return best, buses
}

// check verifies that a passenger could really follow the journey.
func (s *sim) check(n *Network, j *Journey, from, to int, start time.Time) error {
	id := func(x int32) int { var v int; fmt.Sscanf(n.Stops[x].ID, "s%d", &v); return v }
	at, now, rode := from, start, false
	var off time.Time
	for _, l := range j.Legs {
		a, b := id(l.From), id(l.To)
		earliest := now
		if l.Walk && rode {
			earliest = off // walking can start as soon as we get off
		}
		if a != at || l.Depart.Before(earliest) {
			return fmt.Errorf("leg does not follow on: %+v", l)
		}
		if l.Walk {
			v, ok := s.walk[[2]int{a, b}]
			if !ok || l.Arrive.Sub(l.Depart) != time.Duration(v)*time.Second {
				return fmt.Errorf("invented walk %+v", l)
			}
			now = l.Arrive
			if rode {
				now = l.Depart.Add(time.Duration(max(v, s.min)) * time.Second)
				if l.To == j.Legs[len(j.Legs)-1].To && id(l.To) == to {
					now = l.Arrive
				}
			}
		} else {
			now, off, rode, at = l.Arrive, l.Arrive, true, b
			if s.change[b] >= 0 {
				now = off.Add(time.Duration(s.change[b]) * time.Second)
			} else if b != to {
				now = off.Add(1000 * time.Hour) // may only walk on
			}
			continue
		}
		at = b
	}
	if at != to {
		return errors.New("does not end at the destination")
	}
	return nil
}

func TestAgainstBruteForce(t *testing.T) {
	found, none := 0, 0
	for seed := range 6000 {
		r := rand.New(rand.NewSource(int64(seed)))
		s, files := random(r)
		n, err := loadFS(files, Options{MinChange: s.min})
		if err != nil {
			t.Fatalf("seed %d: %v", seed, err)
		}
		for range 10 {
			from, to := r.Intn(s.stops), r.Intn(s.stops)
			if from == to {
				continue
			}
			day := time.Date(2026, 3, 28+r.Intn(3), 0, 0, 0, 0, time.UTC) // clocks change on the 29th
			secs := r.Intn(86400)
			at := day.Add(time.Duration(secs) * time.Second)
			start := time.Date(at.Year(), at.Month(), at.Day(), 0, 0, secs, 0, n.loc)
			want, buses := s.solve(from, to, start.Unix(), n.loc, day)
			j, err := n.Plan(Query{From: []int32{int32(from)}, To: []int32{int32(to)}, At: at, DaysAhead: 1})
			where := fmt.Sprintf("seed %d: s%d->s%d at %v", seed, from, to, start)
			var no *NoJourney
			if errors.As(err, &no) {
				if want != never {
					t.Fatalf("%s: said impossible (%v), but can arrive %v", where, err, time.Unix(want, 0).In(n.loc))
				}
				none++
				continue
			}
			if err != nil || want == never {
				t.Fatalf("%s: err=%v journey=%+v but brute force found nothing", where, err, j)
			}
			found++
			if j.Arrive.Unix() != want || j.Buses() != buses {
				t.Fatalf("%s: arrive %v with %d buses, want %v with %d", where, j.Arrive, j.Buses(), time.Unix(want, 0).In(n.loc), buses)
			}
			if err := s.check(n, j, from, to, start); err != nil {
				t.Fatalf("%s: %v\n%+v", where, err, j.Legs)
			}
			// Nobody could leave later and do as well.
			if buses > 0 {
				later, b := s.solve(from, to, j.Depart.Unix()+1, n.loc, day)
				if later <= want && b <= buses {
					t.Fatalf("%s: could leave later than %v\n%+v", where, j.Depart, j.Legs)
				}
			}
		}
	}
	t.Logf("%d journeys, %d impossible", found, none)
	if found < 1000 || none < 1000 {
		t.Fatal("random cases are not varied enough")
	}
}

// ---- Specific behaviour ----

func small(t *testing.T, extra map[string]string) *Network {
	t.Helper()
	files := map[string]string{
		"stops.txt":      "stop_id,stop_name\nA,Alpha\nB,Beta\nC,Gamma\n",
		"routes.txt":     "route_id,route_short_name\nr,7\n",
		"trips.txt":      "route_id,trip_id\nr,t\n",
		"stop_times.txt": "trip_id,stop_sequence,stop_id,arrival_time,departure_time\nt,1,A,08:00,08:00\nt,2,B,,\nt,3,C,08:20,08:20\n",
	}
	for k, v := range extra {
		files[k] = v
	}
	n, err := loadFS(feed(files), Options{MinChange: 180})
	if err != nil {
		t.Fatal(err)
	}
	return n
}

func plan(n *Network, from, to string, hhmm string) (*Journey, error) {
	a, _ := n.FindStops(from)
	b, _ := n.FindStops(to)
	at, _ := time.Parse("2006-01-02 15:04", "2026-06-01 "+hhmm)
	return n.Plan(Query{From: a, To: b, At: at, DaysAhead: 1})
}

func TestMissingTimesAreFilledIn(t *testing.T) {
	j, err := plan(small(t, nil), "alpha", "Beta", "07:00")
	if err != nil || j.Arrive.Format("15:04") != "08:10" {
		t.Fatal(j, err)
	}
}

func TestFrequencies(t *testing.T) {
	n := small(t, map[string]string{"frequencies.txt": "trip_id,start_time,end_time,headway_secs\nt,06:00,10:00,600\n"})
	j, err := plan(n, "A", "C", "07:05")
	if err != nil || j.Depart.Format("15:04") != "07:10" || j.Arrive.Format("15:04") != "07:30" {
		t.Fatal(j, err)
	}
}

func TestImpossibleSaysWhy(t *testing.T) {
	_, err := plan(small(t, nil), "C", "A", "07:00")
	var no *NoJourney
	if !errors.As(err, &no) || !strings.Contains(no.Reason, "no bus ever") {
		t.Fatal(err)
	}
}

func TestBadTripIsReported(t *testing.T) {
	n := small(t, map[string]string{"stop_times.txt": "trip_id,stop_sequence,stop_id,arrival_time,departure_time\nt,1,A,09:00,09:00\nt,2,B,08:00,08:00\n"})
	if len(n.Warnings) != 1 || n.TripCount != 0 {
		t.Fatal(n.Warnings)
	}
}

func TestNearbyWalkingIsOptIn(t *testing.T) {
	files := map[string]string{
		"stops.txt":      "stop_id,stop_name,stop_lat,stop_lon\nA,A,51,0\nB1,B north,51.01,0\nB2,B south,51.0108,0\nC,C,51.02,0\n",
		"routes.txt":     "route_id\nr\n",
		"trips.txt":      "route_id,trip_id\nr,1\nr,2\n",
		"stop_times.txt": "trip_id,stop_sequence,stop_id,arrival_time,departure_time\n1,1,A,08:00,08:00\n1,2,B1,08:10,08:10\n2,1,B2,08:20,08:20\n2,2,C,08:30,08:30\n",
	}
	for radius, possible := range map[float64]bool{0: false, 150: true} {
		n, err := loadFS(feed(files), Options{MinChange: 180, WalkRadius: radius})
		if err != nil {
			t.Fatal(err)
		}
		if j, err := plan(n, "A", "C", "07:00"); (err == nil) != possible {
			t.Fatal(radius, j, err)
		}
	}
}

func TestSampleFeedZippedWithWeekend(t *testing.T) {
	name := filepath.Join(t.TempDir(), "city.zip")
	out, err := os.Create(name)
	if err != nil {
		t.Fatal(err)
	}
	z := zip.NewWriter(out)
	sources, _ := filepath.Glob("examples/city/*.txt")
	for _, src := range sources {
		data, err := os.ReadFile(src)
		if err != nil {
			t.Fatal(err)
		}
		w, _ := z.Create("city/" + filepath.Base(src))
		w.Write(data)
	}
	z.Close()
	out.Close()
	n, err := Load(name, Options{MinChange: 180})
	if err != nil {
		t.Fatal(err)
	}
	a, _ := n.FindStops("Central Station")
	b, _ := n.FindStops("AIR")
	ask := func(day int) (*Journey, error) {
		return n.Plan(Query{From: a, To: b, At: time.Date(2026, 12, day, 7, 55, 0, 0, time.UTC), DaysAhead: 1})
	}
	if j, err := ask(1); err != nil || j.Arrive.Format("15:04") != "09:05" || j.Buses() != 3 { // Tuesday
		t.Fatal(j, err)
	}
	if j, err := ask(5); err == nil { // Saturday: nothing runs Saturday or Sunday
		t.Fatal(j)
	}
}

func TestSameNameFarApartMustBeChosen(t *testing.T) {
	n := small(t, map[string]string{"stops.txt": "stop_id,stop_name,stop_lat,stop_lon\nA,Church,51,0\nB,Church,52,0\nC,Gamma,53,0\n"})
	if _, err := n.FindStops("Church"); err == nil || !strings.Contains(err.Error(), "use an id") {
		t.Fatal(err)
	}
}

func TestUnknownServiceIsReported(t *testing.T) {
	n := small(t, map[string]string{"calendar_dates.txt": "service_id,date,exception_type\nx,20260601,1\n"})
	if len(n.Warnings) != 1 || !strings.Contains(n.Warnings[0], "never run") {
		t.Fatal(n.Warnings)
	}
}
