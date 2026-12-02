"""Attack recount: every reported number is recomputed from the output with separate code
(a plain flood fill here), on generated and collision inputs."""

import unittest

from .support import (
    STEP_RE, KPI_RE, find_cell, flood, grid_scenario, make_scenario, parse_grid_scenario,
    run_cli, write_file,
)


def recount(text, stdout, pick_seconds=5.0):
    """Walk the printed steps; each leg between anchors must equal a plain BFS distance."""
    rows, products, requested, has_end = parse_grid_scenario(text)
    s = find_cell(rows, "S")
    e = find_cell(rows, "E") if has_end else s
    lines = stdout.splitlines()
    anchor = s
    leg_moves = 0
    total_moves = 0
    picks = []
    problems = []
    for line in lines[1:-1]:
        m = STEP_RE.match(line)
        if m.group(2) is not None:
            leg_moves += 1
            continue
        cell = (int(m.group(6)), int(m.group(7)))
        expected = flood(rows, anchor).get(cell)  # the picker stands on a walkable cell
        if expected is None:
            problems.append(f"pick cell {cell} is not walkable")
            continue
        if leg_moves != expected:
            problems.append(f"leg to {cell} has {leg_moves} moves, BFS says {expected}")
        total_moves += leg_moves
        leg_moves = 0
        anchor = cell
        picks.append(m.group(4))
    final = flood(rows, anchor).get(e)
    if final is None or leg_moves != final:
        problems.append(f"last leg has {leg_moves} moves, BFS says {final}")
    total_moves += leg_moves
    kpi = KPI_RE.match(lines[-1])
    if float(kpi.group(3)) != total_moves:
        problems.append(f"KPI distance {kpi.group(3)} but {total_moves} moves printed")
    if abs(float(kpi.group(2)) - (total_moves + pick_seconds * len(picks))) > 1e-9:
        problems.append(f"KPI time {kpi.group(2)} differs from moves + picks")
    if sorted(picks) != sorted(requested):
        problems.append(f"picked {sorted(picks)} but requested {sorted(requested)}")
    return problems


class RecountTests(unittest.TestCase):
    def test_generated_layouts_recount_to_the_printed_numbers(self):
        for family in ("open", "aisles", "serpentine", "random", "pockets"):
            for seed in range(2):
                with self.subTest(family=family, seed=seed):
                    text = make_scenario(family, seed, 10, 12, 6)
                    run = run_cli(write_file(text))
                    self.assertEqual(run.returncode, 0, run.stderr)
                    self.assertEqual(recount(text, run.stdout), [])

    def test_collision_inputs_recount_with_every_entry_counted(self):
        text = grid_scenario(
            ["S.....E", "......."],
            [("1", "milk", (0, 2)), ("2", "milk", (0, 4)), ("3", "eggs", (0, 4))],
            ["1", "2", "3"],
        )
        run = run_cli(write_file(text))
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual(recount(text, run.stdout), [])


if __name__ == "__main__":
    unittest.main()
