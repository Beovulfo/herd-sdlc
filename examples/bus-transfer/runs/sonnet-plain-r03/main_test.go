package main

import (
	"strings"
	"testing"
	"testing/fstest"
	"time"
)

func feedFS(extra map[string]string) fstest.MapFS {
	files := map[string]string{
		"stops.txt":  "\xEF\xBB\xBFstop_id,stop_name\nA,Alpha\nB,Beta\nC,Gamma\nD,Delta\n",
		"routes.txt": "route_id,route_short_name\nr1,1\nr2,2\n",
		"trips.txt":  "route_id,service_id,trip_id\nr1,wk,t1\nr2,wk,t2\nr2,wk,t3\n",
		"stop_times.txt": "trip_id,arrival_time,departure_time,stop_id,stop_sequence\n" +
			"t1,08:00,08:00,A,1\nt1,08:10,08:10,B,2\n" +
			"t2,08:12,08:12,B,1\nt2,08:20,08:20,C,2\n" +
			"t3,24:30,24:30,B,1\nt3,24:40,24:40,C,2\n",
		"calendar.txt": "service_id,monday,tuesday,wednesday,thursday,friday,saturday,sunday,start_date,end_date\n" +
			"wk,1,1,1,1,1,0,0,20260101,20261231\n",
	}
	for k, v := range extra {
		files[k] = v
	}
	m := fstest.MapFS{}
	for k, v := range files {
		m[k] = &fstest.MapFile{Data: []byte(v)}
	}
	return m
}

func ask(t *testing.T, fsys fstest.MapFS, date, from, to, at string, change int32) (int, string) {
	t.Helper()
	d, err := time.Parse("2006-01-02", date)
	if err != nil {
		t.Fatal(err)
	}
	f, err := load(fsys, d)
	if err != nil {
		t.Fatal(err)
	}
	var out strings.Builder
	code, err := f.Answer(&out, from, to, at, d, change*60)
	if err != nil {
		t.Fatal(err)
	}
	return code, out.String()
}

func TestAnswers(t *testing.T) {
	for _, c := range []struct {
		name, date, from, to, at string
		change                   int32
		code                     int
		want                     string
	}{
		{"change is long enough", "2026-12-01", "A", "C", "07:00", 2, 0, "Arrive 08:20 (1 change)"},
		{"change too tight", "2026-12-01", "alpha", "Gamma", "07:00", 3, 0, "Arrive 00:40 (+1 day)"},
		{"previous day after midnight", "2026-12-02", "B", "C", "00:15", 3, 0, "Arrive 00:40 (0 changes)"},
		{"Sunday waits for Monday", "2026-12-06", "B", "C", "07:00", 3, 0, "Arrive 08:20 (+1 day)"},
		{"unserved stop", "2026-12-01", "A", "D", "07:00", 3, 1, "no bus serves the destination"},
		{"wrong direction", "2026-12-01", "C", "A", "07:00", 3, 1, "NO JOURNEY"},
		{"same stop", "2026-12-01", "A", "A", "07:00", 3, 0, "already"},
	} {
		code, out := ask(t, feedFS(nil), c.date, c.from, c.to, c.at, c.change)
		if code != c.code || !strings.Contains(out, c.want) {
			t.Errorf("%s: code %d, output:\n%s", c.name, code, out)
		}
	}
}

func TestFrequenciesAndBlankTimes(t *testing.T) {
	fsys := feedFS(map[string]string{
		"stop_times.txt": "trip_id,arrival_time,departure_time,stop_id,stop_sequence\n" +
			"t1,00:00,00:00,A,1\nt1,,,B,2\nt1,00:20,00:20,C,3\n",
		"frequencies.txt": "trip_id,start_time,end_time,headway_secs\nt1,06:00,09:00,900\n",
	})
	if _, out := ask(t, fsys, "2026-12-01", "A", "B", "07:01", 3); !strings.Contains(out, "Arrive 07:25") {
		t.Error(out)
	}
}

func TestBadData(t *testing.T) {
	_, err := load(feedFS(map[string]string{
		"stop_times.txt": "trip_id,arrival_time,departure_time,stop_id,stop_sequence\nt1,09:00,09:00,A,1\nt1,08:00,08:00,B,2\n",
	}), time.Now())
	if err == nil || !strings.Contains(err.Error(), "backwards") {
		t.Fatal(err)
	}
}
