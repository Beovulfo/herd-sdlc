package main

import (
	"bytes"
	"strings"
	"testing"
	"testing/fstest"
	"time"
)

func feed(files map[string]string) fstest.MapFS {
	base := map[string]string{
		"stops.txt":    "\ufeffstop_id,stop_name\nA,Alpha\nB,Beta\nC,Gamma\n",
		"routes.txt":   "route_id,route_short_name\nr,7\n",
		"calendar.txt": "service_id,monday,tuesday,wednesday,thursday,friday,saturday,sunday,start_date,end_date\ns,1,1,1,1,1,1,1,20260101,20261231\n",
		"trips.txt":    "route_id,service_id,trip_id\nr,s,t1\nr,s,t2\n",
		"stop_times.txt": "trip_id,arrival_time,departure_time,stop_id,stop_sequence\n" +
			"t1,08:00,08:00,A,1\nt1,08:10,08:10,B,2\n" +
			"t2,08:12,08:12,B,1\nt2,08:20,08:20,C,2\n",
	}
	for k, v := range files {
		base[k] = v
	}
	fsys := fstest.MapFS{}
	for k, v := range base {
		fsys[k] = &fstest.MapFile{Data: []byte(v)}
	}
	return fsys
}

func plan(t *testing.T, files map[string]string, change time.Duration) (*Journey, Failure) {
	t.Helper()
	n, err := LoadFS(feed(files), Options{MinChange: change})
	if err != nil {
		t.Fatal(err)
	}
	return n.Plan([]int32{0}, []int32{2}, monday, 7*3600, 12*time.Hour)
}

func TestMinimumChangeTime(t *testing.T) {
	if _, why := plan(t, nil, 2*time.Minute); why != Found {
		t.Fatal("a 2 minute connection should be allowed with a 2 minute minimum")
	}
	if _, why := plan(t, nil, 3*time.Minute); why != NoneInTime {
		// Tomorrow's buses have the same tight connection.
		t.Fatal("a 2 minute connection must be refused with a 3 minute minimum, got", why)
	}
}

func TestReasons(t *testing.T) {
	oneWay := "trip_id,arrival_time,departure_time,stop_id,stop_sequence\nt1,08:00,08:00,A,1\nt1,08:10,08:10,B,2\n"
	if _, why := plan(t, map[string]string{"stop_times.txt": oneWay}, time.Minute); why != NotLinked {
		t.Fatal("want NotLinked, got", why)
	}
	old := "service_id,monday,tuesday,wednesday,thursday,friday,saturday,sunday,start_date,end_date\ns,1,1,1,1,1,1,1,20200101,20201231\n"
	if _, why := plan(t, map[string]string{"calendar.txt": old}, time.Minute); why != NoService {
		t.Fatal("want NoService, got", why)
	}
}

func TestFrequenciesAndBlankTimes(t *testing.T) {
	j, why := plan(t, map[string]string{
		"trips.txt": "route_id,service_id,trip_id\nr,s,t1\n",
		"stop_times.txt": "trip_id,arrival_time,departure_time,stop_id,stop_sequence\n" +
			"t1,06:00,06:00,A,1\nt1,,,B,2\nt1,06:20,06:20,C,3\n",
		"frequencies.txt": "trip_id,start_time,end_time,headway_secs,exact_times\nt1,06:00,09:00,900,1\n",
	}, time.Minute)
	if why != Found || j.Arrive != 7*3600+20*60 {
		t.Fatalf("got %v %+v", why, j)
	}
}

func TestBadData(t *testing.T) {
	for name, stopTimes := range map[string]string{
		"goes back in time": "t1,08:00,08:00,A,1\nt1,07:00,07:00,B,2\n",
		"unknown stop_id":   "t1,08:00,08:00,Q,1\n",
		"bad time":          "t1,8h,8h,A,1\n",
	} {
		_, err := LoadFS(feed(map[string]string{"stop_times.txt": "trip_id,arrival_time,departure_time,stop_id,stop_sequence\n" + stopTimes}), Options{MinChange: time.Minute})
		if err == nil || !strings.Contains(err.Error(), name) {
			t.Errorf("want error %q, got %v", name, err)
		}
	}
}

func TestCommandLine(t *testing.T) {
	for _, c := range []struct {
		to, want string
		code     int
	}{
		{"University", "Change at Station [S] (20 min between buses)", 0},
		{"Z", "NO JOURNEY", 1},
		{"Nowhere", "no stop called", 2},
	} {
		var out, errOut bytes.Buffer
		// A 15 minute minimum forces the later connecting bus.
		code := run([]string{"-data", "example", "-min-change", "15m", "-from", "airport", "-to", c.to, "-date", "2026-12-01", "-time", "07:55"}, nil, &out, &errOut)
		if code != c.code || !strings.Contains(out.String()+errOut.String(), c.want) {
			t.Errorf("to %s: exit %d\n%s%s", c.to, code, &out, &errOut)
		}
	}
}
