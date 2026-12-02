package busplan

import (
	"errors"
	"fmt"
	"math/rand"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"
)

const calendarAll = "service_id,monday,tuesday,wednesday,thursday,friday,saturday,sunday,start_date,end_date\n" +
	"ALL,1,1,1,1,1,1,1,20261201,20261231\n"

var testDate = time.Date(2026, 12, 1, 0, 0, 0, 0, time.UTC)

func hm(h, m int) int { return h*3600 + m*60 }

func writeFeed(tb testing.TB, files map[string]string) string {
	tb.Helper()
	dir := tb.TempDir()
	for name, content := range files {
		if err := os.WriteFile(filepath.Join(dir, name), []byte(content), 0o644); err != nil {
			tb.Fatal(err)
		}
	}
	return dir
}

func baseFeed() map[string]string {
	return map[string]string{
		"stops.txt": "stop_id,stop_name,stop_lat,stop_lon\n" +
			"A,Alpha,50.0,4.0\nB,Bravo,50.001,4.0\nC,Charlie,50.002,4.0\nD,Delta,50.003,4.0\n",
		"routes.txt": "route_id,route_short_name,route_long_name\nR1,1,One\nR2,2,Two\n",
		"trips.txt": "route_id,service_id,trip_id,trip_headsign\n" +
			"R1,ALL,T1,Charlie\nR2,ALL,T2,Delta\nR2,ALL,T3,Delta\nR2,ALL,T4,Delta\n",
		"stop_times.txt": "trip_id,arrival_time,departure_time,stop_id,stop_sequence\n" +
			"T1,08:00:00,08:00:00,A,1\nT1,08:10:00,08:10:00,B,2\nT1,08:20:00,08:20:00,C,3\n" +
			"T2,08:12:00,08:12:00,B,1\nT2,08:30:00,08:30:00,D,2\n" +
			"T3,08:05:00,08:05:00,B,1\nT3,08:20:00,08:20:00,D,2\n" +
			"T4,08:20:00,08:20:00,B,1\nT4,08:40:00,08:40:00,D,2\n",
		"calendar.txt": calendarAll,
	}
}

func plan(t *testing.T, dir, from, to string, date time.Time, depart, buffer, window int) (*Journey, error) {
	t.Helper()
	net, err := Load(dir, Options{})
	if err != nil {
		t.Fatal(err)
	}
	o, err := net.FindStops(from)
	if err != nil {
		t.Fatal(err)
	}
	d, err := net.FindStops(to)
	if err != nil {
		t.Fatal(err)
	}
	return net.NewPlanner().Plan(Query{
		Origin: o, Destination: d, Date: date, Depart: depart, MinTransfer: buffer, Window: window,
	})
}

func TestDirectRide(t *testing.T) {
	j, err := plan(t, writeFeed(t, baseFeed()), "Alpha", "Charlie", testDate, hm(7, 55), 180, 6*3600)
	if err != nil {
		t.Fatal(err)
	}
	if j.Arrive != hm(8, 20) || j.Transfers != 0 || len(j.Legs) != 1 {
		t.Fatalf("got arrive %s, %d transfers, %d legs", FormatClock(j.Arrive), j.Transfers, len(j.Legs))
	}
	if j.Legs[0].Trip != "T1" || j.Legs[0].Route != "1" {
		t.Fatalf("unexpected leg %+v", j.Legs[0])
	}
}

func TestTransferBufferDecidesConnection(t *testing.T) {
	dir := writeFeed(t, baseFeed())

	// T1 reaches Bravo at 08:10. T2 leaves Bravo at 08:12: too soon for a
	// 3-minute change, so the journey must use T4 at 08:20 (arrive 08:40).
	j, err := plan(t, dir, "Alpha", "Delta", testDate, hm(7, 55), 180, 6*3600)
	if err != nil {
		t.Fatal(err)
	}
	if j.Arrive != hm(8, 40) || j.Transfers != 1 {
		t.Fatalf("buffer 180s: got arrive %s, %d transfers", FormatClock(j.Arrive), j.Transfers)
	}
	if j.Legs[1].Trip != "T4" {
		t.Fatalf("buffer 180s: expected to board T4, got %s", j.Legs[1].Trip)
	}

	// With a 2-minute change, T2 at 08:12 is exactly on time.
	j, err = plan(t, dir, "Alpha", "Delta", testDate, hm(7, 55), 120, 6*3600)
	if err != nil {
		t.Fatal(err)
	}
	if j.Arrive != hm(8, 30) || j.Legs[1].Trip != "T2" {
		t.Fatalf("buffer 120s: got arrive %s via %s", FormatClock(j.Arrive), j.Legs[1].Trip)
	}
	if j.Legs[1].Wait != 120 {
		t.Fatalf("buffer 120s: wait = %d, want 120", j.Legs[1].Wait)
	}
}

func TestFootpathTransfer(t *testing.T) {
	f := baseFeed()
	f["stops.txt"] += "B2,Bravo Platform 2,50.001,4.0005\n"
	f["trips.txt"] += "R2,ALL,T7,Delta\n"
	f["stop_times.txt"] += "T7,08:17:00,08:17:00,B2,1\nT7,08:25:00,08:25:00,D,2\n"
	f["transfers.txt"] = "from_stop_id,to_stop_id,transfer_type,min_transfer_time\nB,B2,2,60\n"
	j, err := plan(t, writeFeed(t, f), "Alpha", "Delta", testDate, hm(7, 55), 180, 6*3600)
	if err != nil {
		t.Fatal(err)
	}
	// T1 reaches Bravo at 08:10, walks 60 s to Platform 2 (08:11), and T7
	// leaves at 08:17, which is after the 3-minute change.
	if j.Arrive != hm(8, 25) || len(j.Legs) != 3 || !j.Legs[1].Walk {
		t.Fatalf("got arrive %s with %d legs: %+v", FormatClock(j.Arrive), len(j.Legs), j.Legs)
	}
	if j.Legs[2].Trip != "T7" {
		t.Fatalf("expected T7 after walking, got %s", j.Legs[2].Trip)
	}
}

func TestTripsAfterMidnight(t *testing.T) {
	f := map[string]string{
		"stops.txt":      "stop_id,stop_name\nA,Alpha\nB,Bravo\n",
		"routes.txt":     "route_id,route_short_name\nR1,1\n",
		"trips.txt":      "route_id,service_id,trip_id\nR1,ALL,N1\n",
		"stop_times.txt": "trip_id,arrival_time,departure_time,stop_id,stop_sequence\nN1,23:50:00,23:50:00,A,1\nN1,24:20:00,24:20:00,B,2\n",
		"calendar.txt":   calendarAll,
	}
	j, err := plan(t, writeFeed(t, f), "Alpha", "Bravo", testDate, hm(23, 0), 180, 6*3600)
	if err != nil {
		t.Fatal(err)
	}
	if j.Arrive != hm(24, 20) || FormatClock(j.Arrive) != "00:20 (+1d)" {
		t.Fatalf("got arrive %s", FormatClock(j.Arrive))
	}
}

func TestCalendarExceptions(t *testing.T) {
	f := map[string]string{
		"stops.txt":          "stop_id,stop_name\nA,Alpha\nB,Bravo\n",
		"routes.txt":         "route_id,route_short_name\nR1,1\n",
		"trips.txt":          "route_id,service_id,trip_id\nR1,WKND,W1\n",
		"stop_times.txt":     "trip_id,arrival_time,departure_time,stop_id,stop_sequence\nW1,09:00:00,09:00:00,A,1\nW1,09:10:00,09:10:00,B,2\n",
		"calendar.txt":       "service_id,monday,tuesday,wednesday,thursday,friday,saturday,sunday,start_date,end_date\nWKND,0,0,0,0,0,0,0,20261201,20261231\n",
		"calendar_dates.txt": "service_id,date,exception_type\nWKND,20261202,1\n",
	}
	dir := writeFeed(t, f)
	_, err := plan(t, dir, "Alpha", "Bravo", testDate, hm(8, 0), 180, 6*3600)
	var nj *NoJourneyError
	if !errors.As(err, &nj) || !strings.Contains(nj.Reason, "no bus service runs on 2026-12-01") {
		t.Fatalf("1 Dec: expected no-journey error, got %v", err)
	}
	j, err := plan(t, dir, "Alpha", "Bravo", testDate.AddDate(0, 0, 1), hm(8, 0), 180, 6*3600)
	if err != nil {
		t.Fatal(err)
	}
	if j.Arrive != hm(9, 10) {
		t.Fatalf("2 Dec: got arrive %s", FormatClock(j.Arrive))
	}
}

func TestFrequencies(t *testing.T) {
	f := map[string]string{
		"stops.txt":       "stop_id,stop_name\nA,Alpha\nB,Bravo\n",
		"routes.txt":      "route_id,route_short_name\nR1,1\n",
		"trips.txt":       "route_id,service_id,trip_id\nR1,ALL,F1\n",
		"stop_times.txt":  "trip_id,arrival_time,departure_time,stop_id,stop_sequence\nF1,00:00:00,00:00:00,A,1\nF1,00:10:00,00:10:00,B,2\n",
		"frequencies.txt": "trip_id,start_time,end_time,headway_secs\nF1,10:00:00,11:00:00,1200\n",
		"calendar.txt":    calendarAll,
	}
	j, err := plan(t, writeFeed(t, f), "Alpha", "Bravo", testDate, hm(10, 5), 180, 6*3600)
	if err != nil {
		t.Fatal(err)
	}
	if j.Arrive != hm(10, 30) || j.Legs[0].Dep != hm(10, 20) {
		t.Fatalf("got arrive %s, board %s", FormatClock(j.Arrive), FormatClock(j.Legs[0].Dep))
	}
}

func TestNoJourneyReasons(t *testing.T) {
	dir := writeFeed(t, baseFeed())
	cases := []struct {
		name, from, to string
		depart, buffer int
		want           string
	}{
		{"origin has no departures", "Charlie", "Alpha", hm(7, 0), 180, "no bus leaves Charlie"},
		{"departs after last bus", "Alpha", "Delta", hm(8, 25), 180, "no bus leaves Alpha"},
		// A 25-minute change makes every connection from Bravo too late.
		{"transfer too long", "Alpha", "Delta", hm(7, 55), 25 * 60, "cannot be reached from Alpha"},
	}
	for _, c := range cases {
		_, err := plan(t, dir, c.from, c.to, testDate, c.depart, c.buffer, 2*3600)
		var nj *NoJourneyError
		if !errors.As(err, &nj) {
			t.Fatalf("%s: expected NoJourneyError, got %v", c.name, err)
		}
		if !strings.Contains(nj.Reason, c.want) {
			t.Fatalf("%s: reason %q does not contain %q", c.name, nj.Reason, c.want)
		}
	}
}

func TestFindStops(t *testing.T) {
	net, err := Load(writeFeed(t, baseFeed()), Options{})
	if err != nil {
		t.Fatal(err)
	}
	if ids, err := net.FindStops("bravo"); err != nil || len(ids) != 1 {
		t.Fatalf("name lookup: %v %v", ids, err)
	}
	if _, err := net.FindStops("nowhere"); err == nil {
		t.Fatal("expected error for unknown stop")
	}
}

// randomFeed builds a feed with nTrips random trips over nStops stops.
func randomFeed(rng *rand.Rand, nStops, nTrips int) map[string]string {
	var stops, routes, trips, times strings.Builder
	stops.WriteString("stop_id,stop_name\n")
	for i := 0; i < nStops; i++ {
		fmt.Fprintf(&stops, "S%d,Stop %d\n", i, i)
	}
	routes.WriteString("route_id,route_short_name\n")
	for r := 0; r < 10; r++ {
		fmt.Fprintf(&routes, "R%d,%d\n", r, r)
	}
	trips.WriteString("route_id,service_id,trip_id\n")
	times.WriteString("trip_id,arrival_time,departure_time,stop_id,stop_sequence\n")
	clock := func(s int) string { return fmt.Sprintf("%02d:%02d:%02d", s/3600, s%3600/60, s%60) }
	for t := 0; t < nTrips; t++ {
		id := fmt.Sprintf("T%d", t)
		fmt.Fprintf(&trips, "R%d,ALL,%s\n", t%10, id)
		k := 2 + rng.Intn(7)
		now := 3600 + rng.Intn(20*3600)
		for seq, s := range rng.Perm(nStops)[:k] {
			dwell := rng.Intn(60)
			fmt.Fprintf(&times, "%s,%s,%s,S%d,%d\n", id, clock(now), clock(now+dwell), s, seq+1)
			now += dwell + 60 + rng.Intn(600)
		}
	}
	return map[string]string{
		"stops.txt":      stops.String(),
		"routes.txt":     routes.String(),
		"trips.txt":      trips.String(),
		"stop_times.txt": times.String(),
		"calendar.txt":   calendarAll,
	}
}

// checkJourney verifies the structural rules every returned journey must obey.
func checkJourney(t *testing.T, j *Journey, buffer int) {
	t.Helper()
	if len(j.Legs) == 0 {
		t.Fatal("journey has no legs")
	}
	prevArr := j.Depart
	lastRideArr := -1
	for i, l := range j.Legs {
		if l.Arr < l.Dep {
			t.Fatalf("leg %d arrives before it departs", i)
		}
		if i > 0 && j.Legs[i-1].ToID != l.FromID {
			t.Fatalf("leg %d does not start where leg %d ends", i, i-1)
		}
		if l.Walk && l.Dep != prevArr {
			t.Fatalf("walk leg %d starts at %d, previous leg ended at %d", i, l.Dep, prevArr)
		}
		if !l.Walk {
			if l.Dep < prevArr {
				t.Fatalf("ride leg %d boards before the previous leg ends", i)
			}
			if lastRideArr >= 0 && l.Dep-lastRideArr < buffer {
				t.Fatalf("ride leg %d: change of %ds is less than the %ds minimum", i, l.Dep-lastRideArr, buffer)
			}
			lastRideArr = l.Arr
		}
		prevArr = l.Arr
	}
	if j.Legs[len(j.Legs)-1].Arr != j.Arrive {
		t.Fatalf("journey arrives %d but last leg arrives %d", j.Arrive, j.Legs[len(j.Legs)-1].Arr)
	}
}

func TestRandomNetworkJourneysAreValid(t *testing.T) {
	rng := rand.New(rand.NewSource(1))
	dir := writeFeed(t, randomFeed(rng, 60, 300))
	net, err := Load(dir, Options{})
	if err != nil {
		t.Fatal(err)
	}
	pl := net.NewPlanner()
	const buffer = 180
	found := 0
	for iter := 0; iter < 400; iter++ {
		o, d := int32(rng.Intn(60)), int32(rng.Intn(60))
		if o == d {
			continue
		}
		j, err := pl.Plan(Query{
			Origin: []int32{o}, Destination: []int32{d}, Date: testDate,
			Depart: rng.Intn(20 * 3600), MinTransfer: buffer, Window: 24 * 3600,
		})
		var nj *NoJourneyError
		if errors.As(err, &nj) {
			continue
		}
		if err != nil {
			t.Fatal(err)
		}
		found++
		checkJourney(t, j, buffer)
	}
	if found < 50 {
		t.Fatalf("only %d journeys found; generator is too sparse to be a useful test", found)
	}
}

func BenchmarkPlanLargeNetwork(b *testing.B) {
	rng := rand.New(rand.NewSource(7))
	net, err := Load(writeFeed(b, randomFeed(rng, 5000, 20000)), Options{})
	if err != nil {
		b.Fatal(err)
	}
	pl := net.NewPlanner()
	q := Query{Origin: []int32{0}, Destination: []int32{4999}, Date: testDate,
		Depart: hm(8, 0), MinTransfer: 180, Window: 24 * 3600}
	b.ResetTimer()
	for i := 0; i < b.N; i++ {
		_, _ = pl.Plan(q)
	}
}
