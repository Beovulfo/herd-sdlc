package main

import (
	"fmt"
	"math/rand"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"
)

type oStop struct {
	s, arr, dep  int
	pickup, drop bool
}
type oTrip struct {
	weekend bool
	st      []oStop
}

func hms(s int) string { return fmt.Sprintf("%d:%02d:%02d", s/3600, s/60%60, s%60) }
func flag01(ok bool) int {
	if ok {
		return 0
	}
	return 1
}

func writeFeed(t testing.TB, files map[string]string) string {
	dir := t.TempDir()
	for name, body := range files {
		if err := os.WriteFile(filepath.Join(dir, name), []byte(body), 0o644); err != nil {
			t.Fatal(err)
		}
	}
	return dir
}

// brute is a deliberately naive solver: every bus run, every boarding and
// alighting stop, one more bus per round.
func brute(trips []oTrip, change map[[2]int][2]int, nStops, from, to int, depart int64, loc *time.Location) (int64, int) {
	const inf = int64(1) << 60
	ready := make([]int64, nStops)
	for i := range ready {
		ready[i] = inf
	}
	best, buses := inf, 0
	ready[from] = depart
	for k, c := range change {
		if k[0] == from && k[1] != from {
			at := depart + int64(c[1])
			ready[k[1]] = min(ready[k[1]], at)
			if k[1] == to {
				best = min(best, at)
			}
		}
	}
	y, m, d := time.Unix(depart, 0).In(loc).Date()
	for round := 1; round <= 12; round++ {
		next := append([]int64(nil), ready...)
		for off := -3; off <= 2; off++ {
			date := time.Date(y, m, d+off, 12, 0, 0, 0, loc)
			base := date.Unix() - 12*3600
			weekend := date.Weekday() == time.Saturday || date.Weekday() == time.Sunday
			for _, tr := range trips {
				if tr.weekend != weekend {
					continue
				}
				on := false
				for _, x := range tr.st {
					if on && x.drop {
						at := base + int64(x.arr)
						if x.s == to && at < best {
							best, buses = at, round
						}
						for k, c := range change {
							if k[0] != x.s {
								continue
							}
							next[k[1]] = min(next[k[1]], at+int64(c[0]))
							if k[1] == to && k[1] != x.s && at+int64(c[1]) < best {
								best, buses = at+int64(c[1]), round
							}
						}
					}
					if x.pickup && ready[x.s] <= base+int64(x.dep) {
						on = true
					}
				}
			}
		}
		ready = next
	}
	if best > depart+2*86400 {
		return -1, 0
	}
	return best, buses
}

func TestAgainstBruteForce(t *testing.T) {
	loc, _ := time.LoadLocation("Europe/Amsterdam")
	found, none := 0, 0
	for seed := 0; seed < 600; seed++ {
		r := rand.New(rand.NewSource(int64(seed)))
		nStops := 4 + r.Intn(9)
		var stops, tripsTxt, times, transfers strings.Builder
		stops.WriteString("stop_id,stop_name\n")
		for i := 0; i < nStops; i++ {
			fmt.Fprintf(&stops, "%d,S%d\n", i, i)
		}
		var routes [][]int
		for i := 0; i < 2+r.Intn(5); i++ {
			seq := []int{}
			for j := 0; j < 2+r.Intn(5); j++ {
				seq = append(seq, r.Intn(nStops)) // loops and repeats allowed
			}
			routes = append(routes, seq)
		}
		var trips []oTrip
		tripsTxt.WriteString("route_id,service_id,trip_id\n")
		times.WriteString("trip_id,arrival_time,departure_time,stop_id,stop_sequence,pickup_type,drop_off_type\n")
		for i := 0; i < 3+r.Intn(30); i++ {
			ri := r.Intn(len(routes))
			tr := oTrip{weekend: r.Intn(4) == 0}
			at := r.Intn(100) * 900 // up to past 24:00
			if r.Intn(15) == 0 {
				at += 24 * 3600
			}
			for j, s := range routes[ri] {
				x := oStop{s: s, pickup: r.Intn(12) != 0, drop: r.Intn(12) != 0}
				if j > 0 {
					at += r.Intn(6) * 300 // zero-length hops and overtaking
					if r.Intn(30) == 0 {
						at += 20 * 3600
					}
				}
				x.arr = at
				at += r.Intn(2) * 120
				x.dep = at
				tr.st = append(tr.st, x)
				fmt.Fprintf(&times, "%d,%s,%s,%d,%d,%d,%d\n", i, hms(x.arr), hms(x.dep), s, j, flag01(x.pickup), flag01(x.drop))
			}
			service := "wd"
			if tr.weekend {
				service = "we"
			}
			fmt.Fprintf(&tripsTxt, "%d,%s,%d\n", ri, service, i)
			trips = append(trips, tr)
		}
		minChange := r.Intn(4) * 100
		change := map[[2]int][2]int{}
		for i := 0; i < nStops; i++ {
			change[[2]int{i, i}] = [2]int{minChange, 0}
		}
		transfers.WriteString("from_stop_id,to_stop_id,transfer_type,min_transfer_time\n")
		for i := 0; i < r.Intn(6); i++ {
			a, b, secs := r.Intn(nStops), r.Intn(nStops), r.Intn(10)*60
			if _, dup := change[[2]int{a, b}]; dup {
				continue
			}
			change[[2]int{a, b}] = [2]int{max(secs, minChange), secs}
			fmt.Fprintf(&transfers, "%d,%d,2,%d\n", a, b, secs)
		}
		routeTxt := "route_id\n"
		for i := range routes {
			routeTxt += fmt.Sprintf("%d\n", i)
		}
		dir := writeFeed(t, map[string]string{
			"agency.txt": "agency_timezone\nEurope/Amsterdam\n", "stops.txt": stops.String(), "routes.txt": routeTxt,
			"trips.txt": tripsTxt.String(), "stop_times.txt": times.String(), "transfers.txt": transfers.String(),
			"calendar.txt": "service_id,monday,tuesday,wednesday,thursday,friday,saturday,sunday,start_date,end_date\n" +
				"wd,1,1,1,1,1,0,0,20200101,20301231\nwe,0,0,0,0,0,1,1,20200101,20301231\n",
		})
		n, err := Load(dir, Options{MinChange: minChange})
		if err != nil {
			t.Fatal(seed, err)
		}
		for q := 0; q < 40; q++ {
			from, to := r.Intn(nStops), r.Intn(nStops)
			if from == to {
				continue
			}
			// Includes both clock-change weekends.
			month, dom := time.Month(3), 27
			if r.Intn(2) == 0 {
				month, dom = 10, 23
			}
			depart := time.Date(2026, month, dom+r.Intn(4), r.Intn(24), r.Intn(60), 0, 0, loc).Unix()
			want, wantBuses := brute(trips, change, nStops, from, to, depart, loc)
			j := n.Search([]int32{int32(from)}, []int32{int32(to)}, depart, 2)
			where := fmt.Sprintf("seed %d: %d->%d at %d", seed, from, to, depart)
			if j == nil {
				if want >= 0 {
					t.Fatalf("%s: found nothing, want arrival %d", where, want)
				}
				none++
				continue
			}
			found++
			if !n.Connected([]int32{int32(from)}, []int32{int32(to)}) {
				t.Fatalf("%s: journey exists but Connected is false", where)
			}
			if j.Arrive != want {
				t.Fatalf("%s: arrive %d, want %d", where, j.Arrive, want)
			}
			// The legs themselves must be a valid journey.
			at, clock, buses, lastBus := int32(from), depart, 0, int64(-1)
			for _, l := range j.Legs {
				if l.From != at || l.Depart < clock || l.Arrive < l.Depart {
					t.Fatalf("%s: broken legs %+v", where, j.Legs)
				}
				if !l.Walk {
					if buses > 0 && l.Depart-lastBus < int64(minChange) {
						t.Fatalf("%s: change too short %+v", where, j.Legs)
					}
					buses, lastBus = buses+1, l.Arrive
				}
				at, clock = l.To, l.Arrive
			}
			if at != int32(to) || clock != want || buses != wantBuses {
				t.Fatalf("%s: ends at %d/%d with %d buses, want %d buses: %+v", where, at, clock, buses, wantBuses, j.Legs)
			}
		}
	}
	t.Logf("%d journeys matched, %d correctly impossible", found, none)
}

// TestBig: a 160x160 street grid, 25,600 stops, 640 routes, ~7.6M stop times.
//
//	BIG=1 go test -run Big -v
func TestBig(t *testing.T) {
	if os.Getenv("BIG") == "" {
		t.Skip("set BIG=1")
	}
	const g = 160
	var stops, routes, trips, times strings.Builder
	stops.WriteString("stop_id,stop_name\n")
	for i := 0; i < g*g; i++ {
		fmt.Fprintf(&stops, "%d,S%d\n", i, i)
	}
	routes.WriteString("route_id\n")
	trips.WriteString("route_id,service_id,trip_id\n")
	times.WriteString("trip_id,arrival_time,departure_time,stop_id,stop_sequence\n")
	r := rand.New(rand.NewSource(1))
	id := 0
	for line := 0; line < 4*g; line++ {
		fmt.Fprintf(&routes, "%d\n", line)
		for start := 5 * 3600; start < 24*3600+1800; start += 900 + r.Intn(120) {
			fmt.Fprintf(&trips, "%d,all,%d\n", line, id)
			at := start
			for k := 0; k < g; k++ {
				i := k
				if line%2 == 1 {
					i = g - 1 - k
				}
				s := (line/4*g + line/2%2*0) + i // horizontal
				if line%4 >= 2 {
					s = i*g + line/4 // vertical
				}
				fmt.Fprintf(&times, "%d,%s,%s,%d,%d\n", id, hms(at), hms(at), s, k)
				at += 60 + r.Intn(60)
			}
			id++
		}
	}
	dir := writeFeed(t, map[string]string{"stops.txt": stops.String(), "routes.txt": routes.String(),
		"trips.txt": trips.String(), "stop_times.txt": times.String(),
		"calendar.txt": "service_id,monday,tuesday,wednesday,thursday,friday,saturday,sunday,start_date,end_date\nall,1,1,1,1,1,1,1,20200101,20301231\n"})
	began := time.Now()
	n, err := Load(dir, Options{MinChange: 180})
	if err != nil {
		t.Fatal(err)
	}
	t.Logf("%d trips, %d stop times, loaded in %v", id, id*g, time.Since(began))
	var total, worst time.Duration
	found := 0
	const queries = 200
	for q := 0; q < queries; q++ {
		depart := time.Date(2026, 12, 1, 5+r.Intn(18), r.Intn(60), 0, 0, time.UTC).Unix()
		began := time.Now()
		if n.Search([]int32{int32(r.Intn(g * g))}, []int32{int32(r.Intn(g * g))}, depart, 2) != nil {
			found++
		}
		d := time.Since(began)
		total, worst = total+d, max(worst, d)
	}
	t.Logf("%d/%d found, average %v, worst %v", found, queries, total/queries, worst)
}
