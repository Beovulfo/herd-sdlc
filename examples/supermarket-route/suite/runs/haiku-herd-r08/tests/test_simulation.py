"""C4 and C7: step-by-step simulation with running KPIs, and a list-order comparison.

C7: one step is one event line (a move or a pick), each carries running distance and time,
and the last KPI line equals the last step.
"""

import re
import unittest

from .support import KPI_RE, STEP_RE, check_trace, kpi_values, make_scenario, run_cli, write_file

TIME_RE = re.compile(r"time=(\S+)")


class SimulationTests(unittest.TestCase):
    def test_each_step_is_one_event_with_running_kpis_for_both_strategies(self):
        text = make_scenario("aisles", 4, 10, 12, 6)
        path = write_file(text)
        for strategy in ("optimized", "list-order"):
            with self.subTest(strategy=strategy):
                run = run_cli(path, "--strategy", strategy)
                self.assertEqual(run.returncode, 0, run.stderr)
                lines = run.stdout.splitlines()
                self.assertTrue(lines[0].startswith(f"ROUTE {strategy}: "))
                steps = lines[1:-1]
                self.assertTrue(all(STEP_RE.match(line) for line in steps))
                distances = [float(STEP_RE.match(line).group(8)) for line in steps]
                times = [float(STEP_RE.match(line).group(9)) for line in steps]
                self.assertEqual(distances, sorted(distances))
                self.assertEqual(times, sorted(times))
                kpi = KPI_RE.match(lines[-1])
                self.assertIsNotNone(kpi)
                self.assertEqual(kpi.group(1), strategy)
                self.assertEqual(float(kpi.group(2)), float(TIME_RE.search(steps[-1]).group(1)))
                self.assertEqual(float(kpi.group(3)), float(STEP_RE.match(steps[-1]).group(8)))
                problems, _ = check_trace(text, run.stdout)
                self.assertEqual(problems, [])

    def test_compare_prints_both_kpis_and_the_saving(self):
        text = make_scenario("open", 2, 9, 9, 6)
        run = run_cli(write_file(text), "--compare")
        self.assertEqual(run.returncode, 0, run.stderr)
        lines = run.stdout.splitlines()
        self.assertEqual(len(lines), 3)
        self.assertTrue(lines[0].startswith("KPI strategy=optimized time-to-prepare-basket="))
        self.assertTrue(lines[1].startswith("KPI strategy=list-order time-to-prepare-basket="))
        self.assertRegex(lines[2], r"^SAVING time=-?\d+\.\d%( distance=-?\d+\.\d%)?$")
        kpis = kpi_values(run.stdout)
        self.assertLessEqual(kpis["optimized"][0], kpis["list-order"][0])

    def test_hand_worked_case_gives_the_hand_numbers(self):
        text = "GRID\nS.....E\nPRODUCTS\n1:milk@0,5\n2:eggs@0,2\nLIST\n1:milk\n2:eggs\n"
        run = run_cli(write_file(text), "--compare")
        self.assertEqual(run.returncode, 0, run.stderr)
        kpis = kpi_values(run.stdout)
        self.assertEqual(kpis["optimized"], (16.0, 6.0))
        self.assertEqual(kpis["list-order"], (22.0, 12.0))


if __name__ == "__main__":
    unittest.main()
