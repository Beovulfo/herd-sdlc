import unittest

from routeopt.gen import generate
from routeopt.mapio import parse_list_lines, parse_map, resolve_list
from routeopt.sim import compare, simulate


class TraceTests(unittest.TestCase):
    def test_trace_events_match_moves_and_picks_for_both_routes(self):
        for family in ("parallel", "grid", "random"):
            text, requested = generate(family, 22, 30, 40, 7, n_requested=15)
            store = parse_map(text)
            products = resolve_list(parse_list_lines("\n".join(requested)), store)
            planner, listed, optimized, kl, ko = compare(store, products)
            for route, kpi in ((listed, kl), (optimized, ko)):
                events = list(simulate(planner, route))
                moves = [e for e in events if e.event == "move"]
                picks = [e for e in events if e.event.startswith("pick ")]
                self.assertEqual(len(moves), kpi.moves, family)
                self.assertEqual(len(picks), len(requested), family)
                self.assertEqual(sorted(e.event[5:] for e in picks), sorted(requested), family)
                self.assertEqual([e.step for e in events[:-1]], list(range(1, len(events))), family)
                for a, b in zip(events, events[1:]):
                    self.assertLessEqual(a.t, b.t)
                    self.assertLessEqual(a.distance, b.distance)
                self.assertEqual(events[-1].event, "done")
                self.assertAlmostEqual(events[-1].t, kpi.time_s, places=9)
                self.assertAlmostEqual(events[-1].distance, kpi.distance_m, places=9)


if __name__ == "__main__":
    unittest.main()
