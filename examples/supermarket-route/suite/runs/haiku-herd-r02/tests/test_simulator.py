import unittest

from routeopt.api import solve
from routeopt.sim import PICK_SECONDS

from tests.support import CORRIDOR, CORRIDOR_OUT, run_cli


class SimulatorTest(unittest.TestCase):
    def test_hand_case_through_the_cli(self):
        result = run_cli(CORRIDOR)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.splitlines(), CORRIDOR_OUT)

    def test_trace_is_step_by_step_with_running_kpis(self):
        sol = solve(CORRIDOR)
        steps = sol.optimized.steps
        self.assertEqual(len(steps), 6 + 3)  # six moves, three picks
        prev_time, prev_dist, prev_picked = 0, 0, 0
        for step in steps:
            if step.kind == "move":
                self.assertEqual(step.time, prev_time + 1)
                self.assertEqual(step.distance, prev_dist + 1)
                self.assertEqual(step.picked, prev_picked)
            else:
                self.assertEqual(step.time, prev_time + PICK_SECONDS)
                self.assertEqual(step.distance, prev_dist)
                self.assertEqual(step.picked, prev_picked + 1)
            prev_time, prev_dist, prev_picked = step.time, step.distance, step.picked
        self.assertEqual(sol.optimized.time, prev_time)
        self.assertEqual(sol.optimized.distance, prev_dist)
        self.assertEqual(sol.optimized.picks, 3)

    def test_baseline_is_the_list_order_on_the_same_map(self):
        sol = solve(CORRIDOR)
        self.assertEqual(sol.baseline.order, ("1", "2", "3"))
        self.assertEqual((sol.baseline.distance, sol.baseline.time), (12, 27))
        self.assertAlmostEqual(sol.time_saving, 100 * (27 - 21) / 27)


if __name__ == "__main__":
    unittest.main()
