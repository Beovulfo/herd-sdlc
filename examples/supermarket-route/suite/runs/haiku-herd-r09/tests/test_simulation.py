import inspect
import re
import unittest

from routeopt.gen import generate
from routeopt.mapio import parse_list_lines, parse_map, resolve_list
from routeopt.sim import compare, simulate
from tests.helpers import DATA, run_cli, write_tmp
import os

LINE = re.compile(r"^step=\d+ t=\d+\.\d\d distance=\d+\.\d pos=\d+,\d+ event=(move|pick \S+|done)$")


class SimulationTests(unittest.TestCase):
    def test_simulation_is_a_generator_emitting_one_event_at_a_time(self):
        text, requested = generate("parallel", 20, 30, 30, 3, n_requested=10)
        store = parse_map(text)
        products = resolve_list(parse_list_lines("\n".join(requested)), store)
        planner, _, optimized, _, _ = compare(store, products)
        gen = simulate(planner, optimized)
        self.assertTrue(inspect.isgenerator(gen))
        first = next(gen)
        self.assertEqual(first.step, 1)  # produced before the rest of the route is walked

    def test_cli_simulate_lines_are_live_format_and_end_with_done(self):
        for route in ("list", "optimized"):
            r = run_cli("simulate", os.path.join(DATA, "corridor.map"), "--route", route)
            self.assertEqual(r.returncode, 0, r.stderr)
            lines = r.stdout.strip().splitlines()
            for line in lines:
                self.assertRegex(line, LINE)
            self.assertTrue(lines[-1].endswith("event=done"))
            self.assertEqual(sum(1 for l in lines if "event=pick" in l), 3)

    def test_final_kpis_match_summary(self):
        r = run_cli("simulate", os.path.join(DATA, "corridor.map"), "--route", "optimized")
        last = r.stdout.strip().splitlines()[-1]
        self.assertIn("t=25.00", last)
        self.assertIn("distance=10.0", last)


if __name__ == "__main__":
    unittest.main()
