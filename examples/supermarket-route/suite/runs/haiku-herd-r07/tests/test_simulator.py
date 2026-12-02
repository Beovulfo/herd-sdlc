"""C2: the simulator steps through the route and its KPIs match a separate recount."""
import os
import tempfile
import unittest

from router.plan import plan_routes
from router.simulate import simulate
from router.store import build_store

from . import support as s


class SimulatorTests(unittest.TestCase):

    def test_hand_case_steps_and_kpis(self):
        code, out, err = s.run_cli("--map", s.fixture("hand", "map.txt"), "--list", s.fixture("hand", "list.txt"))
        self.assertEqual(code, 0, err)
        self.assertIn("KPI route=optimized time_to_prepare=23 distance=8", out.splitlines())
        self.assertIn("KPI route=baseline time_to_prepare=25 distance=10", out.splitlines())
        self.assertIn("STEP 11 kind=move pos=1,0 distance=8 time=23", out.splitlines())

    def test_simulate_is_step_by_step(self):
        store = build_store(open(s.fixture("hand", "map.txt"), encoding="utf-8").read())
        opt, _ = plan_routes(store)
        steps = simulate(opt.units())
        first = next(steps)  # one step at a time, not all at once
        self.assertEqual((first.index, first.kind, first.distance, first.time), (1, "move", 1, 1))
        rest = list(steps)
        self.assertEqual(rest[-1].distance, 8)
        self.assertEqual(rest[-1].time, 23)

    def test_kpis_are_running_totals(self):
        text = open(s.fixture("aisles", "map.txt"), encoding="utf-8").read()
        lst = open(s.fixture("aisles", "list.txt"), encoding="utf-8").read()
        store = build_store(text, lst)
        for route in plan_routes(store):
            prev_d = prev_t = 0
            for step in simulate(route.units()):
                self.assertGreaterEqual(step.distance, prev_d)
                self.assertGreater(step.time, prev_t)
                prev_d, prev_t = step.distance, step.time

    def test_empty_list_has_no_steps(self):
        with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False) as handle:
            handle.write("")
            empty = handle.name
        try:
            code, out, err = s.run_cli("--map", s.fixture("hand", "map.txt"), "--list", empty)
        finally:
            os.unlink(empty)
        self.assertEqual(code, 0, err)
        lines = out.splitlines()
        self.assertFalse([line for line in lines if line.startswith("STEP")])
        self.assertIn("KPI route=optimized time_to_prepare=0 distance=0", lines)
        self.assertIn("SAVING time=0.0%", lines)

    def test_collision_both_products_are_picked(self):
        text = s.render(
            [list(r) for r in ["#######", "S.....#", "#.###.#", "#.....#", "#######"]],
            [("1", "Milk", 2, 2), ("5", "Bread", 2, 2)],
        )
        store = build_store(text, "1:Milk\n5:Bread\n")
        opt, _ = plan_routes(store)
        picks = [u for u in opt.units() if u[0] == "pick"]
        self.assertEqual(sorted(p[2] for p in picks), ["1", "5"])
        self.assertEqual(len(set(p[1] for p in picks)), 1)  # both taken from the same access cell


if __name__ == "__main__":
    unittest.main()
