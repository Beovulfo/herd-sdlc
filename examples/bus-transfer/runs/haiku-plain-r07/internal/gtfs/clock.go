// Package gtfs loads a GTFS timetable (the standard text-file format for
// public transport) into compact in-memory arrays.
package gtfs

import (
	"fmt"
	"strconv"
	"strings"
	"time"
)

// NoTime marks a missing arrival or departure time in stop_times.txt.
const NoTime = int32(-1 << 31)

// ParseClock parses a GTFS time "HH:MM:SS" into seconds after the start of
// its service day. Hours may be 24 or more for trips that run past midnight.
// An empty field yields NoTime.
func ParseClock(s string) (int32, error) {
	s = strings.TrimSpace(s)
	if s == "" {
		return NoTime, nil
	}
	parts := strings.Split(s, ":")
	if len(parts) != 3 {
		return 0, fmt.Errorf("bad time %q", s)
	}
	var v [3]int
	for i, p := range parts {
		n, err := strconv.Atoi(strings.TrimSpace(p))
		if err != nil || n < 0 {
			return 0, fmt.Errorf("bad time %q", s)
		}
		v[i] = n
	}
	if v[1] > 59 || v[2] > 59 {
		return 0, fmt.Errorf("bad time %q", s)
	}
	return int32(v[0]*3600 + v[1]*60 + v[2]), nil
}

// ParseDate parses a GTFS date "YYYYMMDD" into the integer 20261201.
func ParseDate(s string) (int32, error) {
	s = strings.TrimSpace(s)
	n, err := strconv.Atoi(s)
	if err != nil || len(s) != 8 {
		return 0, fmt.Errorf("bad date %q", s)
	}
	return int32(n), nil
}

// DateOf returns the calendar date of t as YYYYMMDD, in t's location.
func DateOf(t time.Time) int32 {
	y, m, d := t.Date()
	return int32(y*10000 + int(m)*100 + d)
}

// AddDays shifts a YYYYMMDD date by n days.
func AddDays(date int32, n int, loc *time.Location) int32 {
	y, m, d := civil(date)
	return DateOf(time.Date(y, time.Month(m), d+n, 12, 0, 0, 0, loc))
}

// Weekday returns the weekday of a YYYYMMDD date, Monday=0 .. Sunday=6.
func Weekday(date int32) int {
	y, m, d := civil(date)
	return (int(time.Date(y, time.Month(m), d, 12, 0, 0, 0, time.UTC).Weekday()) + 6) % 7
}

// ServiceDayStart returns the Unix time at which service day `date` starts.
// GTFS defines it as noon minus 12 hours, which stays correct across DST changes.
func ServiceDayStart(date int32, loc *time.Location) int64 {
	y, m, d := civil(date)
	return time.Date(y, time.Month(m), d, 12, 0, 0, 0, loc).Unix() - 12*3600
}

func civil(date int32) (int, int, int) {
	return int(date / 10000), int(date / 100 % 100), int(date % 100)
}
