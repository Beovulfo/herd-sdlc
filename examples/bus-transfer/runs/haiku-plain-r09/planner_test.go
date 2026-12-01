package busplan

import (
	"errors"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"
)

// writeFeed writes a GTFS feed (name -> CSV text) into a temp dir and loads it.
func writeFeed(t *testing.T, files map[string]string) *Network {
	t.Helper()
	defaults := map[string]string{
		"routes.txt":     "route_id,route_short_name\n",
		"trips.txt":      "route_id,service_id,trip_id\n",
		"stop_times.txt": "trip_id,arrival_time,departure_time,stop_id,stop_sequence\n",
	}
	for name, body := range defaults {
		if _, ok := files[name]; !ok {
			files[name] = body
		}
	}
	dir := t.TempDir()
	for name, body := range files {
		if err := os.WriteFile(filepath.Join(dir, name), []byte(body), 0o644); err != nil {
			t.Fatal(err)
		}
	}
	n, err := Load(dir)
	if err != nil {
		t.Fatalf("load: %v", err)
	}
	return n
}

// everyDay is a calendar that runs all week for the test period.
const everyDay = "service_id,monday,tuesday,wednesday,thursday,friday,saturday,sunday,start_date,end_date\n" +
	"WK,1,1,1,1,1,1,1,20261101,20261231\n"

func sec(h, m int) int32 { return int32(h*3600 + m*60) }

func mustPlan(t *testing.T, n *Network, q Query) *Journey {
	t.Helper()
	j, err := n.Plan(q)
	if err != nil {
		t.Fatalf("plan %+v: %v", q, err)
	}
	return j
}

func checkNoJourney(t *testing.T, n *Network, q Query, wantSubstr string) {
	t.Helper()
	_, err := n.Plan(q)
	var nj *NoJourneyError
	if !errors.As(err, &nj) {
		t.Fatalf("expected NoJourneyError, got %v", err)
	}
	if !strings.Contains(nj.Message, wantSubstr) {
		t.Fatalf("message %q does not contain %q", nj.Message, wantSubstr)
	}
}

func TestDirectRide(t *testing.T) {
	n := writeFeed(t, map[string]string{
		"stops.txt":  "stop_id,stop_name\nA,Alpha\nB,Beta\n",
		"routes.txt": "route_id,route_short_name\nR1,1\n",
		"trips.txt":  "route_id,service_id,trip_id,trip_headsign\nR1,WK,T1,Beta Town\n",
		"stop_times.txt": "trip_id,arrival_time,departure_time,stop_id,stop_sequence\n" +
			"T1,08:00:00,08:00:00,A,1\nT1,08:20:00,08:20:00,B,2\n",
		"calendar.txt": everyDay,
	})
	j := mustPlan(t, n, Query{From: "Alpha", To: "Beta", Date: "2026-12-01", Depart: "07:50"})
	if j.arrive != sec(8, 20) {
		t.Fatalf("arrival %s, want 08:20", j.ArriveTime)
	}
	if len(j.Legs) != 1 || j.Legs[0].Mode != "bus" || j.Legs[0].Route != "1" || j.Legs[0].Headsign != "Beta Town" {
		t.Fatalf("unexpected legs: %+v", j.Legs)
	}
	if j.Legs[0].Stops != 1 {
		t.Fatalf("stops = %d, want 1", j.Legs[0].Stops)
	}
}

func TestDepartureTooLateIsExplained(t *testing.T) {
	n := writeFeed(t, map[string]string{
		"stops.txt":  "stop_id,stop_name\nA,Alpha\nB,Beta\n",
		"routes.txt": "route_id,route_short_name\nR1,1\n",
		"trips.txt":  "route_id,service_id,trip_id\nR1,WK,T1\n",
		"stop_times.txt": "trip_id,arrival_time,departure_time,stop_id,stop_sequence\n" +
			"T1,08:00:00,08:00:00,A,1\nT1,08:20:00,08:20:00,B,2\n",
		"calendar.txt": everyDay,
	})
	checkNoJourney(t, n, Query{From: "Alpha", To: "Beta", Date: "2026-12-01", Depart: "09:00"},
		"departing at or after 09:00")
	checkNoJourney(t, n, Query{From: "Alpha", To: "Beta", Date: "2026-12-01", Depart: "09:00"},
		"earliest journey that day leaves at 08:00 and arrives at 08:20")
}

func TestNotConnected(t *testing.T) {
	n := writeFeed(t, map[string]string{
		"stops.txt":  "stop_id,stop_name\nA,Alpha\nB,Beta\nC,Island\n",
		"routes.txt": "route_id,route_short_name\nR1,1\n",
		"trips.txt":  "route_id,service_id,trip_id\nR1,WK,T1\n",
		"stop_times.txt": "trip_id,arrival_time,departure_time,stop_id,stop_sequence\n" +
			"T1,08:00:00,08:00:00,A,1\nT1,08:20:00,08:20:00,B,2\n",
		"calendar.txt": everyDay,
	})
	checkNoJourney(t, n, Query{From: "Alpha", To: "Island", Date: "2026-12-01", Depart: "07:00"},
		"no bus services link these stops")
}

func TestNoServiceOnThatDate(t *testing.T) {
	n := writeFeed(t, map[string]string{
		"stops.txt":  "stop_id,stop_name\nA,Alpha\nB,Beta\n",
		"routes.txt": "route_id,route_short_name\nR1,1\n",
		"trips.txt":  "route_id,service_id,trip_id\nR1,WK,T1\n",
		"stop_times.txt": "trip_id,arrival_time,departure_time,stop_id,stop_sequence\n" +
			"T1,08:00:00,08:00:00,A,1\nT1,08:20:00,08:20:00,B,2\n",
		"calendar.txt": "service_id,monday,tuesday,wednesday,thursday,friday,saturday,sunday,start_date,end_date\n" +
			"WK,0,0,0,0,0,1,0,20261101,20261231\n", // Saturdays only
	})
	// 2026-12-01 is a Tuesday.
	checkNoJourney(t, n, Query{From: "Alpha", To: "Beta", Date: "2026-12-01", Depart: "07:00"},
		"no bus services link these stops that day")
}

func TestChangeTimeIsEnforced(t *testing.T) {
	files := func(t3arr string) map[string]string {
		return map[string]string{
			"stops.txt":  "stop_id,stop_name\nA,Alpha\nB,Beta\nC,Gamma\n",
			"routes.txt": "route_id,route_short_name\nR1,1\nR2,2\nR3,3\n",
			"trips.txt":  "route_id,service_id,trip_id\nR1,WK,T1\nR2,WK,T2\nR3,WK,T3\n",
			"stop_times.txt": "trip_id,arrival_time,departure_time,stop_id,stop_sequence\n" +
				"T1,08:00:00,08:00:00,A,1\nT1,08:10:00,08:10:00,B,2\n" +
				"T2,08:12:00,08:12:00,B,1\nT2,08:30:00,08:30:00,C,2\n" +
				"T3,08:14:00,08:14:00,B,1\nT3," + t3arr + ",,C,2\n",
			"calendar.txt": everyDay,
		}
	}
	// Default 3-minute change: arriving 08:10 means boarding from 08:13.
	// T2 leaves at 08:12, too early; T3 leaves at 08:14 and arrives 08:35.
	n := writeFeed(t, files("08:35:00"))
	j := mustPlan(t, n, Query{From: "Alpha", To: "Gamma", Date: "2026-12-01", Depart: "07:55"})
	if j.arrive != sec(8, 35) {
		t.Fatalf("with 3 min change: arrival %s, want 08:35 (T2 is too tight)", j.ArriveTime)
	}
	if len(j.Legs) != 2 || j.Legs[1].TripID != "T3" {
		t.Fatalf("expected transfer onto T3, got %+v", j.Legs)
	}
	// With a 1-minute change, T2 at 08:12 is reachable and arrives at 08:30.
	j = mustPlan(t, n, Query{From: "Alpha", To: "Gamma", Date: "2026-12-01", Depart: "07:55", Transfer: time.Minute})
	if j.arrive != sec(8, 30) || j.Legs[1].TripID != "T2" {
		t.Fatalf("with 1 min change: got arrival %s via %+v, want 08:30 via T2", j.ArriveTime, j.Legs)
	}
}

func TestFootpathTransfer(t *testing.T) {
	n := writeFeed(t, map[string]string{
		"stops.txt":  "stop_id,stop_name\nA,Alpha\nX,Xbus\nY,Ywalk\nC,Gamma\n",
		"routes.txt": "route_id,route_short_name\nR1,1\nR2,2\n",
		"trips.txt":  "route_id,service_id,trip_id\nR1,WK,T1\nR2,WK,T2\n",
		"stop_times.txt": "trip_id,arrival_time,departure_time,stop_id,stop_sequence\n" +
			"T1,08:00:00,08:00:00,A,1\nT1,08:10:00,08:10:00,X,2\n" +
			"T2,08:20:00,08:20:00,Y,1\nT2,08:40:00,08:40:00,C,2\n",
		"calendar.txt":  everyDay,
		"transfers.txt": "from_stop_id,to_stop_id,transfer_type,min_transfer_time\nX,Y,2,120\n",
	})
	j := mustPlan(t, n, Query{From: "Alpha", To: "Gamma", Date: "2026-12-01", Depart: "07:55"})
	if j.arrive != sec(8, 40) {
		t.Fatalf("arrival %s, want 08:40", j.ArriveTime)
	}
	if len(j.Legs) != 3 || j.Legs[1].Mode != "walk" || j.Legs[1].From != "Xbus" || j.Legs[1].To != "Ywalk" {
		t.Fatalf("expected bus, walk, bus; got %+v", j.Legs)
	}
}

func TestAfterMidnightRunOfYesterdaysService(t *testing.T) {
	n := writeFeed(t, map[string]string{
		"stops.txt":  "stop_id,stop_name\nB,Beta\nC,Gamma\n",
		"routes.txt": "route_id,route_short_name\nN1,N1\n",
		"trips.txt":  "route_id,service_id,trip_id\nN1,WK,TN\n",
		"stop_times.txt": "trip_id,arrival_time,departure_time,stop_id,stop_sequence\n" +
			"TN,25:10:00,25:10:00,B,1\nTN,25:30:00,25:30:00,C,2\n",
		"calendar.txt": everyDay,
	})
	// Tuesday night's 25:10 run is found on Wednesday 2026-12-02 and arrives 01:30
	// after Wednesday's midnight.
	j := mustPlan(t, n, Query{From: "Beta", To: "Gamma", Date: "2026-12-02", Depart: "00:00"})
	if j.arrive != sec(1, 30) {
		t.Fatalf("arrival %s (%d s), want 01:30", j.ArriveTime, j.arrive)
	}
	if j.DepartTime != "01:10" || j.ArriveTime != "01:30" {
		t.Fatalf("times %s -> %s, want 01:10 -> 01:30", j.DepartTime, j.ArriveTime)
	}
}

func TestInterpolatedStopTimes(t *testing.T) {
	n := writeFeed(t, map[string]string{
		"stops.txt":  "stop_id,stop_name\nA,Alpha\nM,Middle\nB,Beta\n",
		"routes.txt": "route_id,route_short_name\nR1,1\n",
		"trips.txt":  "route_id,service_id,trip_id\nR1,WK,T1\n",
		"stop_times.txt": "trip_id,arrival_time,departure_time,stop_id,stop_sequence\n" +
			"T1,09:00:00,09:00:00,A,1\nT1,,,M,2\nT1,09:30:00,09:30:00,B,3\n",
		"calendar.txt": everyDay,
	})
	j := mustPlan(t, n, Query{From: "Alpha", To: "Middle", Date: "2026-12-01", Depart: "08:59"})
	if j.arrive != sec(9, 15) {
		t.Fatalf("interpolated arrival %s, want 09:15", j.ArriveTime)
	}
}

func TestSameStopIsZeroLegs(t *testing.T) {
	n := writeFeed(t, map[string]string{
		"stops.txt":    "stop_id,stop_name\nA,Alpha\n",
		"calendar.txt": everyDay,
	})
	j := mustPlan(t, n, Query{From: "Alpha", To: "Alpha", Date: "2026-12-01", Depart: "08:00"})
	if len(j.Legs) != 0 || j.arrive != sec(8, 0) {
		t.Fatalf("expected no legs and arrival 08:00, got %+v", j)
	}
}

func TestUnknownStopSuggests(t *testing.T) {
	n := writeFeed(t, map[string]string{
		"stops.txt":    "stop_id,stop_name\nA,Central Station\n",
		"calendar.txt": everyDay,
	})
	_, err := n.Plan(Query{From: "Central", To: "Central Station", Date: "2026-12-01", Depart: "08:00"})
	if err == nil || !strings.Contains(err.Error(), "did you mean: Central Station") {
		t.Fatalf("expected suggestion, got %v", err)
	}
}

func TestBadInputs(t *testing.T) {
	n := writeFeed(t, map[string]string{
		"stops.txt":    "stop_id,stop_name\nA,Alpha\nB,Beta\n",
		"calendar.txt": everyDay,
	})
	for _, q := range []Query{
		{From: "Alpha", To: "Beta", Date: "2026-12-01", Depart: "8am"},
		{From: "Alpha", To: "Beta", Date: "01/12/2026", Depart: "08:00"},
		{From: "Alpha", To: "Beta", Date: "2026-12-01", Depart: "08:00", Transfer: -time.Minute},
	} {
		if _, err := n.Plan(q); err == nil {
			t.Errorf("query %+v: expected an error", q)
		}
	}
}

func TestRejectsUnknownStopInStopTimes(t *testing.T) {
	dir := t.TempDir()
	files := map[string]string{
		"stops.txt":      "stop_id,stop_name\nA,Alpha\n",
		"routes.txt":     "route_id,route_short_name\nR1,1\n",
		"trips.txt":      "route_id,service_id,trip_id\nR1,WK,T1\n",
		"stop_times.txt": "trip_id,arrival_time,departure_time,stop_id,stop_sequence\nT1,08:00:00,08:00:00,ZZ,1\n",
		"calendar.txt":   everyDay,
	}
	for name, body := range files {
		if err := os.WriteFile(filepath.Join(dir, name), []byte(body), 0o644); err != nil {
			t.Fatal(err)
		}
	}
	if _, err := Load(dir); err == nil || !strings.Contains(err.Error(), `unknown stop_id "ZZ"`) {
		t.Fatalf("expected unknown stop error, got %v", err)
	}
}
