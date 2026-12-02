import re
import unittest

from routeopt.generate import generate

from tests.support import (CORRIDOR, chain_distance, candidates, distance_function,
                           read_store, run_cli)

PICK = 5
TRACE = re.compile(r"^t=(\d+) pos=(\d+),(\d+) dist=(\d+) picked=(\d+)$")


def recount_trace(lines):
    """Recount distance and time from trace lines alone (no routeopt code)."""
    moves = picks = 0
    prev_t = 0
    prev_picked = 0
    for line in lines:
        t, _, _, _, picked = map(int, TRACE.match(line).groups())
        if picked == prev_picked:
            moves += 1
            assert t == prev_t + 1
        else:
            picks += 1
            assert t == prev_t + PICK
        prev_t, prev_picked = t, picked
    return moves, prev_t, picks


def parse_output(stdout):
    blocks, current = {}, None
    summary = {}
    for line in stdout.splitlines():
        if line.endswith(" route:"):
            current = line.split()[0]
            blocks[current] = []
        elif TRACE.match(line):
            blocks[current].append(line)
        else:
            key, _, rest = line.partition(": ")
            summary[key] = rest
    return blocks, summary


class RecountTest(unittest.TestCase):
    def _check(self, text):
        result = run_cli(text, extra=["--trace"])
        self.assertEqual(result.returncode, 0, result.stderr)
        blocks, summary = parse_output(result.stdout)

        opt_moves, opt_time, opt_picks = recount_trace(blocks["optimized"])
        base_moves, base_time, base_picks = recount_trace(blocks["baseline"])
        self.assertEqual(summary["optimized"], f"distance={opt_moves} time={opt_time}")
        self.assertEqual(summary["baseline"], f"distance={base_moves} time={base_time}")

        rows, start, end, products, listed = read_store(text)
        dist = distance_function(rows)
        cand_lists = [candidates(rows, products[p][1], products[p][2]) for p in listed]
        own_base = chain_distance(dist, start, end, cand_lists)
        self.assertEqual(base_moves, own_base)
        self.assertEqual(base_time, own_base + PICK * len(listed))
        self.assertEqual(opt_picks, len(listed))

        saving = 100.0 * (base_time - opt_time) / base_time if base_time else 0.0
        self.assertEqual(summary["saving"],
                         f"time={saving:.1f}% distance={100.0 * (base_moves - opt_moves) / base_moves:.1f}%")

    def test_corridor_numbers_recounted(self):
        self._check(CORRIDOR)

    def test_generated_stores_recounted(self):
        for family, seed in (("aisles", 3), ("blobs", 4), ("serpentine", 6), ("islands", 8)):
            with self.subTest(family=family, seed=seed):
                self._check(generate(family, seed, 30, 20, n=12, list_size=9))


if __name__ == "__main__":
    unittest.main()
