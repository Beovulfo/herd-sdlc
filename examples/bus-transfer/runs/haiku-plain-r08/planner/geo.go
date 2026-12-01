package planner

import (
	"math"
)

// walkSpeedMPS is the walking speed used to time transfers (about 4.7 km/h).
const walkSpeedMPS = 1.3

// buildFootpaths links every pair of stops at most maxM metres apart (straight
// line, equirectangular projection) and returns the links in CSR form. A
// non-positive maxM produces no links. Walking is one hop: walking chains are
// not composed, which keeps the search simple and matches how riders move
// between nearby stops.
func buildFootpaths(stops []Stop, maxM float64) (off, to, sec []int32) {
	S := len(stops)
	off = make([]int32, S+1)
	if maxM <= 0 || S == 0 {
		return off, nil, nil
	}
	var lat0, lon0 float64
	for _, s := range stops {
		lat0 += s.Lat
		lon0 += s.Lon
	}
	lat0 /= float64(S)
	lon0 /= float64(S)
	const mPerDegLat = 110574.0
	mPerDegLon := 111320.0 * math.Cos(lat0*math.Pi/180)

	type cell struct{ x, y int64 }
	xs := make([]float64, S)
	ys := make([]float64, S)
	cellOf := make([]cell, S)
	grid := make(map[cell][]int32)
	for i, s := range stops {
		xs[i] = (s.Lon - lon0) * mPerDegLon
		ys[i] = (s.Lat - lat0) * mPerDegLat
		c := cell{int64(math.Floor(xs[i] / maxM)), int64(math.Floor(ys[i] / maxM))}
		cellOf[i] = c
		grid[c] = append(grid[c], int32(i))
	}
	for i := 0; i < S; i++ {
		off[i] = int32(len(to))
		c := cellOf[i]
		for dx := int64(-1); dx <= 1; dx++ {
			for dy := int64(-1); dy <= 1; dy++ {
				for _, j := range grid[cell{c.x + dx, c.y + dy}] {
					if int(j) == i {
						continue
					}
					d := math.Hypot(xs[i]-xs[j], ys[i]-ys[j])
					if d <= maxM {
						to = append(to, j)
						sec = append(sec, int32(math.Ceil(d/walkSpeedMPS)))
					}
				}
			}
		}
	}
	off[S] = int32(len(to))
	return off, to, sec
}
