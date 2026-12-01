package planner

import (
	"fmt"
	"strconv"
	"strings"
	"time"
)

// ParseDate parses YYYY-MM-DD into days since 1970-01-01.
func ParseDate(s string) (int32, error) {
	t, err := time.Parse("2006-01-02", strings.TrimSpace(s))
	if err != nil {
		return 0, fmt.Errorf("bad date %q: want YYYY-MM-DD", s)
	}
	return int32(t.Unix() / secondsPerDay), nil
}

// FormatDate is the inverse of ParseDate.
func FormatDate(day int32) string {
	return time.Unix(int64(day)*secondsPerDay, 0).UTC().Format("2006-01-02")
}

// ParseClock parses HH:MM or HH:MM:SS into seconds after midnight. Hours may
// exceed 23, as in GTFS, for times after midnight of the service day.
func ParseClock(s string) (int32, error) {
	parts := strings.Split(strings.TrimSpace(s), ":")
	if len(parts) < 2 || len(parts) > 3 {
		return 0, fmt.Errorf("bad time %q: want HH:MM or HH:MM:SS", s)
	}
	var v [3]int
	for i, p := range parts {
		x, err := strconv.Atoi(p)
		if err != nil || x < 0 {
			return 0, fmt.Errorf("bad time %q: want HH:MM or HH:MM:SS", s)
		}
		v[i] = x
	}
	if v[1] > 59 || v[2] > 59 {
		return 0, fmt.Errorf("bad time %q: minutes and seconds must be below 60", s)
	}
	return int32(v[0]*3600 + v[1]*60 + v[2]), nil
}

// FormatClock prints seconds after midnight as HH:MM, adding "(+n)" for times
// on a later day.
func FormatClock(sec int32) string {
	days := sec / secondsPerDay
	rem := sec % secondsPerDay
	s := fmt.Sprintf("%02d:%02d", rem/3600, rem%3600/60)
	if days > 0 {
		s += fmt.Sprintf(" (+%d)", days)
	}
	return s
}
