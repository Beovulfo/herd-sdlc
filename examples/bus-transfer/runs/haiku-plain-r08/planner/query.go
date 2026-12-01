package planner

import (
	"errors"
	"fmt"
	"slices"
	"sort"
	"strings"
)

// Query asks for the earliest arrival between two places.
type Query struct {
	From, To  string // a stop_id, or an exact stop name (all stops with that name are used)
	Day       int32  // service date, see ParseDate
	Depart    int32  // seconds after midnight of Day; may exceed 86400 for after-midnight service
	MinChange int32  // seconds that must pass between getting off one vehicle and boarding the next
}

// NoStopError means a stop name or id matches nothing in the network.
type NoStopError struct {
	Role, Query string
	Suggestions []string
}

func (e *NoStopError) Error() string {
	msg := fmt.Sprintf("%s stop %q matches no stop", e.Role, e.Query)
	if len(e.Suggestions) > 0 {
		msg += ". Did you mean: " + strings.Join(e.Suggestions, ", ") + "?"
	}
	return msg
}

// NoJourneyError means no journey satisfies the query. Reason says why.
type NoJourneyError struct {
	Reason string
}

func (e *NoJourneyError) Error() string { return e.Reason }

// Plan returns the journey that arrives earliest at the destination, leaving no
// earlier than q.Depart. If no journey exists the error is a *NoJourneyError
// explaining why.
func (n *Network) Plan(q Query) (*Journey, error) {
	if q.MinChange < 0 {
		return nil, errors.New("minimum change time cannot be negative")
	}
	origins, err := n.resolve("origin", q.From)
	if err != nil {
		return nil, err
	}
	dests, err := n.resolve("destination", q.To)
	if err != nil {
		return nil, err
	}
	for _, o := range origins {
		if slices.Contains(dests, o) {
			return nil, &NoJourneyError{Reason: "origin and destination are the same stop"}
		}
	}
	if j := n.search(origins, dests, q.Day, q.Depart, q.MinChange); j != nil {
		return j, nil
	}
	if q.MinChange > 0 {
		if j := n.search(origins, dests, q.Day, q.Depart, 0); j != nil {
			return nil, &NoJourneyError{Reason: fmt.Sprintf(
				"No journey allows the %d-minute change between buses. Without that allowance the earliest arrival would be %s, but it needs a shorter change.",
				q.MinChange/60, FormatClock(j.Arrive))}
		}
	}
	return nil, &NoJourneyError{Reason: n.diagnose(origins, dests, q)}
}

// resolve maps a stop id, or else a stop name, to stop indices.
func (n *Network) resolve(role, s string) ([]int32, error) {
	s = strings.TrimSpace(s)
	if s == "" {
		return nil, &NoStopError{Role: role, Query: s}
	}
	if i, ok := n.stopByID[s]; ok {
		return []int32{i}, nil
	}
	if ids := n.stopsByName[strings.ToLower(s)]; len(ids) > 0 {
		return ids, nil
	}
	return nil, &NoStopError{Role: role, Query: s, Suggestions: n.suggest(s, 8)}
}

func (n *Network) suggest(s string, max int) []string {
	low := strings.ToLower(s)
	var out []string
	for key, ids := range n.stopsByName {
		if strings.Contains(key, low) {
			out = append(out, n.Stops[ids[0]].Name)
		}
	}
	sort.Strings(out)
	if len(out) > max {
		out = out[:max]
	}
	return out
}

// diagnose explains a failed search in plain words, from cheapest checks to
// most expensive.
func (n *Network) diagnose(origins, dests []int32, q Query) string {
	from, to := n.Stops[origins[0]].Name, n.Stops[dests[0]].Name
	day := FormatDate(q.Day)
	if q.Day < n.feedFirst || q.Day >= n.feedFirst+n.feedDays {
		return fmt.Sprintf("%s is outside the timetable period, which runs from %s to %s.",
			day, FormatDate(n.feedFirst), FormatDate(n.feedFirst+n.feedDays-1))
	}
	if !n.anyTripRuns(q.Day) {
		return fmt.Sprintf("No buses run on %s.", day)
	}
	connected := false
	for _, o := range origins {
		for _, d := range dests {
			if n.comp[o] == n.comp[d] {
				connected = true
			}
		}
	}
	if !connected {
		return fmt.Sprintf("No journey exists: no bus route or walking link connects %s and %s, at any time.", from, to)
	}
	isOrigin := make([]bool, len(n.Stops))
	for _, o := range origins {
		isOrigin[o] = true
	}
	// Same window as search: service day - 1 (after midnight) and service day.
	last := int32(-1)
	for _, c := range n.conns {
		if !isOrigin[c.From] {
			continue
		}
		svc := n.Trips[c.Trip].Service
		if n.runs(svc, q.Day) && c.Dep > last {
			last = c.Dep
		}
		if tail := c.Dep - secondsPerDay; tail >= 0 && tail > last && n.runs(svc, q.Day-1) {
			last = tail
		}
	}
	if last < 0 {
		return fmt.Sprintf("No buses leave %s on %s.", from, day)
	}
	if last < q.Depart {
		return fmt.Sprintf("The last bus from %s on %s leaves at %s, before %s.",
			from, day, FormatClock(last), FormatClock(q.Depart))
	}
	return fmt.Sprintf("No bus from %s reaches %s on %s after %s. Buses leave %s until %s, but none of them connects to %s.",
		from, to, day, FormatClock(q.Depart), from, FormatClock(last), to)
}
