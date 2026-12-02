package main

// Which services run on which dates (calendar.txt, calendar_dates.txt).

import (
	"fmt"
	"io/fs"
	"strings"
	"time"
)

type service struct {
	days       [7]bool // indexed by time.Weekday
	start, end int     // yyyymmdd, inclusive; zero if not in calendar.txt
	exceptions map[int]bool
}

func (s *service) runs(date time.Time) bool {
	d := ymd(date)
	if v, ok := s.exceptions[d]; ok {
		return v
	}
	return d >= s.start && d <= s.end && s.days[date.Weekday()]
}

func ymd(t time.Time) int { return t.Year()*10000 + int(t.Month())*100 + t.Day() }

func parseDate(s string) (int, error) {
	t, err := time.Parse("20060102", s)
	if err != nil {
		return 0, fmt.Errorf("bad date %q", s)
	}
	return ymd(t), nil
}

func (n *Network) service(id string) int32 {
	if i, ok := n.serviceIdx[id]; ok {
		return i
	}
	i := int32(len(n.services))
	n.serviceIdx[strings.Clone(id)] = i
	n.services = append(n.services, service{exceptions: map[int]bool{}})
	return i
}

func (n *Network) loadCalendar(fsys fs.FS) error {
	n.serviceIdx = map[string]int32{}
	for _, f := range []string{"calendar.txt", "calendar_dates.txt"} {
		if _, err := fs.Stat(fsys, f); err == nil {
			n.hasCalendar = true
		}
	}
	err := each(fsys, "calendar.txt", []string{"service_id", "start_date", "end_date"}, true, func(t *table) error {
		s := &n.services[n.service(t.get("service_id"))]
		names := []string{"sunday", "monday", "tuesday", "wednesday", "thursday", "friday", "saturday"}
		for i, d := range names {
			s.days[i] = t.get(d) == "1"
		}
		var err error
		if s.start, err = parseDate(t.get("start_date")); err != nil {
			return err
		}
		s.end, err = parseDate(t.get("end_date"))
		return err
	})
	if err != nil {
		return err
	}
	return each(fsys, "calendar_dates.txt", []string{"service_id", "date", "exception_type"}, true, func(t *table) error {
		d, err := parseDate(t.get("date"))
		if err != nil {
			return err
		}
		n.services[n.service(t.get("service_id"))].exceptions[d] = t.get("exception_type") == "1"
		return nil
	})
}
