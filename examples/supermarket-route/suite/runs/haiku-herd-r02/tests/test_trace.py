import re
import unittest

from routeopt.generate import generate

from tests.support import CORRIDOR, ROOT, run_cli

LINE = re.compile(r"^t=(\d+) pos=(\d+),(\d+) dist=(\d+) picked=(\d+)$")
NEIGHBOUR = {(0, 1), (0, -1), (1, 0), (-1, 0)}


def _blocks(stdout):
    blocks, current = {}, None
    for line in stdout.splitlines():
        if line.endswith(" route:"):
            current = blocks.setdefault(line.split()[0], [])
        elif LINE.match(line):
            current.append(LINE.match(line).groups())
    return blocks


class TraceTest(unittest.TestCase):
    def _check_block(self, lines, expected_moves, expected_picks, rows):
        self.assertEqual(len(lines), expected_moves + expected_picks)
        start = next((r, c) for r, row in enumerate(rows) for c, ch in enumerate(row) if ch == "S")
        t, r, c, dist, picked = 0, start[0], start[1], 0, 0
        for groups in lines:
            nt, nr, nc, nd, npk = map(int, groups)
            if npk == picked:  # a move
                self.assertEqual(nt, t + 1)
                self.assertEqual(nd, dist + 1)
                self.assertIn((nr - r, nc - c), NEIGHBOUR)
                self.assertNotEqual(rows[nr][nc], "#")
            else:  # a pick
                self.assertEqual(nt, t + 5)
                self.assertEqual(nd, dist)
                self.assertEqual((nr, nc), (r, c))
                self.assertEqual(npk, picked + 1)
            t, r, c, dist, picked = nt, nr, nc, nd, npk
        return t, dist, picked

    def test_one_line_per_move_or_pick_for_both_routes(self):
        from tests.support import read_store
        text = generate("aisles", 5, 40, 30, n=12, list_size=10)
        result = run_cli(text, extra=["--trace"])
        self.assertEqual(result.returncode, 0, result.stderr)
        rows = read_store(text)[0]
        blocks = _blocks(result.stdout)
        self.assertEqual(set(blocks), {"optimized", "baseline"})
        for name in ("optimized", "baseline"):
            lines = blocks[name]
            moves = sum(1 for i, g in enumerate(lines) if i == 0 or int(g[4]) == int(lines[i - 1][4]))
            picks = len(lines) - moves
            self.assertEqual(picks, 10)
            self.assertTrue(lines)
            self._check_block(lines, moves, picks, rows)

    def test_corridor_trace_matches_hand_case(self):
        result = run_cli(CORRIDOR, extra=["--trace"])
        blocks = _blocks(result.stdout)
        self.assertEqual(blocks["optimized"][0], ("1", "1", "1", "1", "0"))
        self.assertEqual(blocks["optimized"][-1], ("21", "1", "6", "6", "3"))
        self.assertEqual(len(blocks["baseline"]), 12 + 3)


if __name__ == "__main__":
    unittest.main()
