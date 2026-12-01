package busplan

import (
	"errors"
	"fmt"
	"strconv"
	"strings"
	"time"
)

const secondsPerDay = 86400

// parseDate accepts YYYY-MM-DD or YYYYMMDD and returns it as an integer YYYYMMDD.
func parseDate(s string) (int, error) {
	s = strings.TrimSpace(s)
	for _, layout := range []string{"2006-01-02", "20060102"} {
		if t, err := time.Parse(layout, s); err == nil {
			return dateInt(t), nil
		}
	}
	return 0, fmt.Errorf("bad date %q: use YYYY-MM-DD", s)
}

func dateInt(t time.Time) int {
	y, m, d := t.Date()
	return y*10000 + int(m)*100 + d
}

func dateOf(d int) time.Time {
	return time.Date(d/10000, time.Month(d/100%100), d%100, 0, 0, 0, 0, time.UTC)
}

func addDays(d, n int) int {
	return dateInt(dateOf(d).AddDate(0, 0, n))
}

func formatDate(d int) string {
	return fmt.Sprintf("%04d-%02d-%02d", d/10000, d/100%100, d%100)
}

// parseClock parses HH:MM or HH:MM:SS into seconds after midnight of the
// service day. Hours may exceed 23: "25:10" means 01:10 the following morning.
func parseClock(s string) (int32, error) {
	parts := strings.Split(strings.TrimSpace(s), ":")
	if len(parts) < 2 || len(parts) > 3 {
		return 0, fmt.Errorf("bad time %q: use HH:MM or HH:MM:SS", s)
	}
	var v [3]int
	for i, p := range parts {
		n, err := strconv.Atoi(p)
		if err != nil || n < 0 {
			return 0, fmt.Errorf("bad time %q: use HH:MM or HH:MM:SS", s)
		}
		v[i] = n
	}
	if v[0] > 999 || v[1] > 59 || v[2] > 59 {
		return 0, fmt.Errorf("bad time %q: minutes and seconds must be below 60", s)
	}
	return int32(v[0]*3600 + v[1]*60 + v[2]), nil
}

// formatClock renders seconds after midnight as HH:MM, with a day marker when
// the time falls on a later day of the service (e.g. "01:10 (+1d)").
func formatClock(sec int32) string {
	days := sec / secondsPerDay
	rem := sec % secondsPerDay
	s := fmt.Sprintf("%02d:%02d", rem/3600, rem%3600/60)
	if days > 0 {
		s += fmt.Sprintf(" (+%dd)", days)
	}
	return s
}

// errNoTimes is returned for a trip that has no usable times at all.
var errNoTimes = errors.New("no arrival or departure times")
