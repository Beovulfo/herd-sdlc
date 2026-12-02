"""C2: step-by-step simulation; KPIs are recounted from the printed trace."""
import unittest

from routeopt.gen import make_map, random_list, FAMILIES, HAND_MAP, HAND_LIST
from routeopt.sim import simulate
from tests import indep


class SimulateTests(unittest.TestCase):
    def test_hand_case_kpis_recount(self):
        st, summ = simulate(HAND_MAP, HAND_LIST)
        steps, summary = indep.parse_steps(st + summ)
        t, d, picks = indep.recount(steps)
        self.assertEqual(picks, 3)
        self.assertEqual(f"optimized: time={t}s distance={d}", summ[0])

    def test_generated_kpis_recount_and_baseline(self):
        for fam in FAMILIES:
            m, items = make_map(fam, 40, 30, seed=7, n_products=10)
            lst = random_list(items, 7, seed=3)
            st, summ = simulate(m, lst)
            steps, _ = indep.parse_steps(st + summ)
            t, d, picks = indep.recount(steps)
            self.assertEqual(picks, 7, fam)
            self.assertEqual(summ[0], f"optimized: time={t}s distance={d}", fam)
            # baseline value recomputed by independent list-order code
            rows, start, end, products = indep.parse_map(m)
            order = [products[ln.split(":")[0]][1:] for ln in lst.splitlines() if ln]
            bd = indep.baseline_distance(rows, start, end, order)
            self.assertEqual(summ[1], f"baseline: time={bd + 3 * 7}s distance={bd}", fam)

    def test_trace_is_step_by_step(self):
        st, _ = simulate(HAND_MAP, HAND_LIST)
        steps, _ = indep.parse_steps(st)
        self.assertEqual(len(steps), 9)  # 6 moves and 3 picks for the hand case
        self.assertEqual([s["kind"] for s in steps].count("pick"), 3)
        self.assertEqual(steps[-1]["at"], (6, 1))  # ends at E


if __name__ == "__main__":
    unittest.main()
