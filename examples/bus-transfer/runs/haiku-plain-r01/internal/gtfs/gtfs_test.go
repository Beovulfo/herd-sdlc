package gtfs

import (
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"

	"busplan/internal/network"
)

// feed is a small GTFS feed covering the awkward cases: calendars and removed
// dates, two platforms with the same name, a missing intermediate time,
// frequency-based service and a connection that is too tight to catch.
var feed = map[string]string{
	"stops.txt": `stop_id,stop_name,stop_lat,stop_lon
S1,Central Station,52.3700,4.9000
S2,Market Square,52.3750,4.9050
S3,General Hospital,52.3800,4.9100
S4,Harbour,52.3720,4.9010
S4B,Harbour,52.3722,4.9012
S5,Airport,52.3100,4.7600
S6,Museum,52.3760,4.9070
`,
	"routes.txt": `route_id,route_short_name,route_long_name,route_type
R1,1,City Line,3
R2,2,Hospital Express,3
`,
	"trips.txt": `route_id,service_id,trip_id
R1,WK,T1
R1,WK,T5
R2,WK,T2
R2,WK,T3
R2,DAILY,T4
`,
	// T1: S1 08:00 -> S2 08:08 -> S4 08:12
	// T2: S2 08:15 -> S3 08:25 (the good connection from S2)
	// T3: S2 08:10 -> S3 08:20 (too early: arrives at S2 at 08:08 + 3 min buffer)
	// T4: S2 09:00 -> S6 (no times) -> S3 09:20 (interpolated middle stop)
	// T5: template S1 07:00 -> S2 07:08, repeated every 10 min from 10:00 to 11:00
	"stop_times.txt": `trip_id,arrival_time,departure_time,stop_id,stop_sequence
T1,08:00:00,08:00:00,S1,1
T1,08:08:00,08:08:00,S2,2
T1,08:12:00,08:12:00,S4,3
T2,08:15:00,08:15:00,S2,1
T2,08:25:00,08:25:00,S3,2
T3,08:10:00,08:10:00,S2,1
T3,08:20:00,08:20:00,S3,2
T4,09:00:00,09:00:00,S2,1
T4,,,S6,2
T4,09:20:00,09:20:00,S3,3
T5,07:00:00,07:00:00,S1,1
T5,07:08:00,07:08:00,S2,2
`,
	"calendar.txt": `service_id,monday,tuesday,wednesday,thursday,friday,saturday,sunday,start_date,end_date
WK,1,1,1,1,1,0,0,20260101,20301231
DAILY,1,1,1,1,1,1,1,20260101,20301231
`,
	"calendar_dates.txt": `service_id,date,exception_type
DAILY,20261201,2
`,
	"frequencies.txt": `trip_id,start_time,end_time,headway_secs
T5,10:00:00,11:00:00,600
`,
	"transfers.txt": `from_stop_id,to_stop_id,transfer_type,min_transfer_time
S4,S4B,2,60
`,
}

func writeFeed(t *testing.T) string {
	t.Helper()
	dir := t.TempDir()
	for name, body := range feed {
		if err := os.WriteFile(filepath.Join(dir, name), []byte(body), 0o644); err != nil {
			t.Fatal(err)
		}
	}
	return dir
}

func load(t *testing.T) *network.Network {
	t.Helper()
	net, rep, err := Load(writeFeed(t), DefaultOptions())
	if err != nil {
		t.Fatal(err)
	}
	if rep.Skipped != 0 {
		t.Fatalf("unexpected skipped rows: %v", rep.Warnings)
	}
	return net
}

func at(day string) time.Time { // day is a YYYY-MM-DD date
	d, err := time.ParseInLocation("2006-01-02", day, time.UTC)
	if err != nil {
		panic(err)
	}
	return d
}

func sec(h, m int) int32 { return int32(h*3600 + m*60) }

func plan(t *testing.T, net *network.Network, from, to string, date time.Time, depart int32) network.Result {
	t.Helper()
	f := net.FindStops(from)
	d := net.FindStops(to)
	if len(f) == 0 || len(d) == 0 {
		t.Fatalf("stop lookup failed: %q %q", from, to)
	}
	return net.Plan(network.Query{From: f, To: d, Date: date, Depart: depart, MinChange: 180})
}

func TestGTFSJourneyWithChange(t *testing.T) {
	net := load(t)
	// Monday: T1 08:00 then T2 08:15; T3 (08:10) is too early after the 08:08 arrival.
	res := plan(t, net, "Central Station", "General Hospital", at("2026-11-30"), sec(7, 55))
	if res.Journey == nil {
		t.Fatalf("no journey: %s", res.Reason)
	}
	j := res.Journey
	if j.Arrive != sec(8, 25) || len(j.Legs) != 2 {
		t.Fatalf("want arrival 08:25 with 2 legs, got %s, %d legs", network.Clock(j.Arrive), len(j.Legs))
	}
	if j.Legs[0].TripID != "T1" || j.Legs[1].TripID != "T2" {
		t.Fatalf("want T1 then T2, got %s then %s", j.Legs[0].TripID, j.Legs[1].TripID)
	}
}

func TestGTFSCalendarDatesRemoval(t *testing.T) {
	net := load(t)
	// Tuesday 2026-12-01: DAILY is removed, WK still runs, so the same journey works.
	res := plan(t, net, "Central Station", "General Hospital", at("2026-12-01"), sec(7, 55))
	if res.Journey == nil || res.Journey.Arrive != sec(8, 25) {
		t.Fatalf("Tuesday: want 08:25, got %+v", res)
	}
	// Sunday 2026-11-29 no WK service: nothing from Central Station after 07:55.
	res = plan(t, net, "Central Station", "General Hospital", at("2026-11-29"), sec(7, 55))
	if res.Journey != nil {
		t.Fatalf("Sunday should have no WK service for T1/T2, got arrival %s", network.Clock(res.Journey.Arrive))
	}
}

func TestGTFSSameNamePlatformsAndInterpolation(t *testing.T) {
	// Walking is switched off here: Central Station and Harbour are about
	// 230 m apart, so walking would legitimately beat the bus and hide the
	// timetable behaviour this test is about.
	net, _, err := Load(writeFeed(t), Options{MaxWalkMeters: 0, WalkSpeedMps: 1.2})
	if err != nil {
		t.Fatal(err)
	}
	// "Harbour" names two platforms; either is a valid destination.
	res := plan(t, net, "Central Station", "Harbour", at("2026-11-30"), sec(7, 55))
	if res.Journey == nil || res.Journey.Arrive != sec(8, 12) {
		t.Fatalf("Harbour: want 08:12, got %+v", res)
	}
	// T4 has no time at Museum; interpolation puts it at 09:10.
	res = plan(t, net, "Market Square", "Museum", at("2026-11-30"), sec(8, 59))
	if res.Journey == nil || res.Journey.Arrive != sec(9, 10) {
		t.Fatalf("Museum (interpolated): want 09:10, got %+v", res)
	}
}

func TestGTFSFrequencyExpansion(t *testing.T) {
	net := load(t)
	res := plan(t, net, "Central Station", "Market Square", at("2026-11-30"), sec(10, 1))
	if res.Journey == nil {
		t.Fatalf("no journey: %s", res.Reason)
	}
	// Runs start every 10 minutes from 10:00. The first after 10:01 is 10:10.
	if res.Journey.Depart != sec(10, 10) || res.Journey.Arrive != sec(10, 18) {
		t.Fatalf("want 10:10 -> 10:18, got %s -> %s",
			network.Clock(res.Journey.Depart), network.Clock(res.Journey.Arrive))
	}
	if !strings.HasPrefix(res.Journey.Legs[0].TripID, "T5@") {
		t.Fatalf("expected a frequency run, got %s", res.Journey.Legs[0].TripID)
	}
}

func TestGTFSNotPossible(t *testing.T) {
	net := load(t)
	res := plan(t, net, "Central Station", "Airport", at("2026-11-30"), sec(7, 0))
	if res.Journey != nil || !strings.Contains(res.Reason, "no bus route connects") {
		t.Fatalf("Airport has no service: got %+v", res)
	}
	res = plan(t, net, "Central Station", "General Hospital", at("2026-11-30"), sec(23, 0))
	if res.Journey != nil || !strings.Contains(res.Reason, "no bus can be caught") {
		t.Fatalf("too late in the day: got %+v", res)
	}
}

func TestFillTimes(t *testing.T) {
	st := []network.StopTime{
		{Stop: 0, Arr: -1, Dep: 100},
		{Stop: 1, Arr: -1, Dep: -1},
		{Stop: 2, Arr: -1, Dep: -1},
		{Stop: 3, Arr: 400, Dep: -1},
	}
	if !fillTimes(st) {
		t.Fatal("fill failed")
	}
	if st[1].Dep != 200 || st[2].Dep != 300 || st[3].Arr != 400 {
		t.Fatalf("bad interpolation: %+v", st)
	}
	if fillTimes([]network.StopTime{{Stop: 0, Arr: -1, Dep: -1}, {Stop: 1, Arr: 5, Dep: 5}}) {
		t.Fatal("a trip with no first time must be rejected")
	}
}
