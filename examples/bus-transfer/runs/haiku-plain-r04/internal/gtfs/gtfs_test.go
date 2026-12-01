package gtfs

import "testing"

func TestParseTime(t *testing.T) {
	cases := map[string]int32{"08:05:00": 8*3600 + 5*60, "25:10": 25*3600 + 10*60, "": NoTime}
	for in, want := range cases {
		got, err := ParseTime(in)
		if err != nil || got != want {
			t.Errorf("ParseTime(%q) = %d, %v; want %d", in, got, err, want)
		}
	}
	for _, bad := range []string{"8", "08:61:00", "xx:00", "1:2:3:4"} {
		if _, err := ParseTime(bad); err == nil {
			t.Errorf("ParseTime(%q): want error", bad)
		}
	}
}

func TestLoadExampleFeed(t *testing.T) {
	feed, err := Load("../../testdata/example")
	if err != nil {
		t.Fatal(err)
	}
	// t1, t2 and n1 plus the twelve runs of frequency-based f1.
	if len(feed.Trips) != 15 {
		t.Fatalf("want 15 trips after frequency expansion, got %d", len(feed.Trips))
	}
	wk := feed.Services["WK"]
	if !wk.Active(20261202) || wk.Active(20261225) || wk.Active(20261205) {
		t.Fatal("WK should run on a Wednesday, not on the 25th (removed), and not on a Saturday")
	}
	if !feed.Services["DAILY"].Active(20261205) {
		t.Fatal("DAILY should run on a Saturday")
	}
}
