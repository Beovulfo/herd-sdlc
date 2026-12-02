"""C6: the CLI prints one STEP line per cell move or pick for each route, then a SAVING line."""
import re
import unittest

from . import support as s

STEP_RE = re.compile(
    r"^STEP (\d+) kind=(move|pick) pos=(\d+),(\d+)( id=\S+)? distance=(\d+) time=(\d+)$"
)


class CliOutputTests(unittest.TestCase):

    def _run(self, name):
        code, out, err = s.run_cli("--map", s.fixture(name, "map.txt"), "--list", s.fixture(name, "list.txt"))
        self.assertEqual(code, 0, err)
        return out.splitlines()

    def test_one_step_line_per_unit_for_each_route(self):
        lines = self._run("small")
        blocks = {}
        current = None
        for line in lines:
            if line.startswith("ROUTE "):
                current = line.split()[1]
                blocks[current] = []
            elif line.startswith("STEP "):
                blocks[current].append(line)
        self.assertEqual(set(blocks), {"optimized", "baseline"})
        for name, steps in blocks.items():
            indexes = [int(STEP_RE.match(x).group(1)) for x in steps]
            self.assertEqual(indexes, list(range(1, len(steps) + 1)), name)

    def test_every_step_line_has_the_fields_and_running_totals(self):
        lines = self._run("aisles")
        prev_d = prev_t = 0
        route_steps = 0
        for line in lines:
            if line.startswith("ROUTE "):
                prev_d = prev_t = 0
                continue
            if not line.startswith("STEP "):
                continue
            match = STEP_RE.match(line)
            self.assertIsNotNone(match, "bad STEP line: %r" % line)
            kind, distance, time = match.group(2), int(match.group(6)), int(match.group(7))
            if kind == "move":
                self.assertEqual(distance, prev_d + 1)
                self.assertEqual(time, prev_t + 1)
            else:
                self.assertEqual(distance, prev_d)
                self.assertEqual(time, prev_t + 5)
                self.assertIsNotNone(match.group(5), "pick line without id")
            prev_d, prev_t = distance, time
            route_steps += 1
        self.assertGreater(route_steps, 0)

    def test_saving_line_comes_last(self):
        lines = self._run("small")
        self.assertTrue(lines[-2].startswith("SAVING time="), lines[-2])
        self.assertTrue(lines[-1].startswith("SAVING distance="), lines[-1])
        kpi = [i for i, line in enumerate(lines) if line.startswith("KPI ")]
        self.assertEqual(len(kpi), 2)
        self.assertTrue(max(kpi) < len(lines) - 2)


if __name__ == "__main__":
    unittest.main()
