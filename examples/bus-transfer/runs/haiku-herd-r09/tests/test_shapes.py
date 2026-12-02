"""C4 (part): correct answers on seeded random networks of several shapes and sizes."""

import os
import random
import tempfile
import unittest

from tests.helpers import (SHAPES, brute_earliest, check_output, cli, fmt, net_text,
                           random_net, random_queries)


class TestShapes(unittest.TestCase):
    def test_every_shape_matches_brute_force(self):
        for shape_no, shape in enumerate(SHAPES):
            rng = random.Random(1000 + shape_no)
            with tempfile.TemporaryDirectory() as d:
                for case in range(40):
                    net = random_net(rng, shape)
                    path = os.path.join(d, f"{shape}{case}.txt")
                    with open(path, "w", encoding="utf-8") as f:
                        f.write(net_text(net))
                    lo, hi = (1300, 1500) if shape == "overnight" else (0, 720)
                    for origin, dest, depart, mc in random_queries(rng, net, 3, depart_hi=hi):
                        depart = max(depart, lo)
                        expected = brute_earliest(net, origin, dest, depart, mc)
                        args = ["--from", origin, "--to", dest, "--depart", fmt(depart),
                                "--min-change", str(mc)]
                        code, out, err = cli(path, *args)
                        if expected is None:
                            self.assertEqual((code, out), (3, ""), (shape, case, args))
                        else:
                            self.assertEqual(code, 0, (shape, case, args, err))
                            check_output(net, origin, dest, depart, mc, out, expected)


if __name__ == "__main__":
    unittest.main()
