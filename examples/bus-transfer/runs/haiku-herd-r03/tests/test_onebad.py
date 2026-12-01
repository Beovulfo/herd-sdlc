"""One broken entry refuses the whole network, even when the query would not use it."""

import json
import os
import tempfile
import unittest

from busplanner import NetworkError, plan
from tests.helpers import run_cli, write_json

NET = {"stops": [{"id": "A", "name": "a"}, {"id": "B", "name": "b"}, {"id": "C", "name": "c"}],
       "routes": [
           {"id": "R", "stops": ["A", "B"],
            "trips": [{"id": "OK", "times": ["08:00", "08:10"]},
                      {"id": "BAD", "times": ["09:00", "08:00"]}]},
           {"id": "S", "stops": ["B", "C"],
            "trips": [{"id": "ALSO-OK", "times": ["08:20", "08:30"]}]},
       ]}


class TestOneBadPart(unittest.TestCase):
    def test_library_refuses_even_for_an_unaffected_query(self):
        with self.assertRaises(NetworkError):
            plan(NET, "B", "C", "08:00")

    def test_cli_exits_one_not_zero(self):
        fd, path = tempfile.mkstemp(suffix=".json")
        os.close(fd)
        try:
            write_json(path, NET)
            result = run_cli(path, "A", "B", "07:00")
            self.assertEqual(result.returncode, 1)
            self.assertIn("decrease", result.stderr)
            self.assertNotIn("Traceback", result.stderr)
        finally:
            os.remove(path)


if __name__ == "__main__":
    unittest.main()
