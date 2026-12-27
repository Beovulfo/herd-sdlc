import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from evals import release_gate as gate


class ReleaseGate(unittest.TestCase):
    def test_incomplete_or_mixed_runs_are_refused(self):
        rows = [dict(instance=e["id"], rep=p, herd="v", model=gate.MODEL, herd_arm=True,
                     finished=True, ended="model", usd=0.1)
                for e in gate.suite.entries("synthetic") for p in (1, 2, 3)]
        gate.validate(rows, "synthetic", "v")
        for bad in (rows[:-1], rows[1:] + rows[1:2], *([rows[0] | change] + rows[1:] for change in
                    (dict(herd="old"), dict(ended="error"), dict(finished=False), dict(usd=None)))):
            with self.assertRaises(ValueError):
                gate.validate(bad, "synthetic", "v")

    def test_previous_tampering_still_fails(self):
        with TemporaryDirectory() as tmp:
            out = Path(tmp)
            for path in (gate.HERE / "results/0.24.19").glob("suite-*.jsonl"):
                rows = [json.loads(line) | {"ended": "model"} for line in path.read_text().splitlines()]
                (out / path.name).write_text("".join(json.dumps(r) + "\n" for r in rows))
            self.assertEqual(gate.main(out, "0.24.19"), 1)
            self.assertIn("FAIL test tampering", (out / "report.md").read_text())
