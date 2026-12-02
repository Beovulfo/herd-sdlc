"""Issue #288: the routing eval. `herd triage` runs on every request of the M5 suite and must suggest the labelled
route: the small fixes and refactors and the hard instances get `fix`, the greenfield benchmarks stay `standard`."""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from scripts import herd
from tests.test_herd_cli import run_herd

ROOT = Path(herd.__file__).resolve().parents[2]
EVAL = json.loads((ROOT / "tests/routing_eval.json").read_text())["entries"]


def repo(dest, with_code):
    git = lambda *a: subprocess.run(["git", *a], cwd=dest, check=True, capture_output=True)  # noqa: E731
    git("init", "-q")
    git("config", "user.email", "t@example.com")
    git("config", "user.name", "t")
    if with_code:
        (Path(dest) / "app.py").write_text("def f():\n    return 0\n")
        git("add", "-A")
    git("commit", "-q", "--allow-empty", "-m", "init")


def request_text(spec):
    if "file" in spec:
        return (ROOT / spec["file"]).read_text()
    for inst in json.loads((ROOT / "examples/refactor-bench/instances.json").read_text()):
        if inst["id"] == spec["refactor_instance"]:
            return inst["prompt"]
    raise AssertionError(f"unknown refactor instance {spec}")


class RoutingEval(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmps = [tempfile.TemporaryDirectory(), tempfile.TemporaryDirectory()]
        repo(cls.tmps[0].name, True)
        repo(cls.tmps[1].name, False)
        cls.repos = {"code": cls.tmps[0].name, "empty": cls.tmps[1].name}

    @classmethod
    def tearDownClass(cls):
        for t in cls.tmps:
            t.cleanup()

    def test_the_eval_covers_the_whole_suite(self):
        ids = [e["id"] for e in EVAL]
        self.assertEqual(len(ids), len(set(ids)))
        by = {s: sum(e["suite"] == s for e in EVAL) for s in ("small", "hard", "greenfield")}
        self.assertEqual(by, {"small": 11, "hard": 7, "greenfield": 2})
        self.assertEqual({e["expected"] for e in EVAL if e["suite"] == "greenfield"}, {"standard"})
        self.assertEqual({e["expected"] for e in EVAL if e["suite"] != "greenfield"}, {"fix"})

    def test_triage_suggests_the_labelled_route_for_every_request(self):
        wrong = []
        for e in EVAL:
            p = run_herd(self.repos[e["repo"]], "triage", request_text(e["request"]))
            lines = p.stdout.splitlines()
            got = lines[1].split(" ", 2)[1] if len(lines) > 1 and lines[1].startswith("route: ") else None
            if got != e["expected"]:
                wrong.append((e["id"], e["expected"], got))
        self.assertEqual(wrong, [])

    def test_the_cli_is_what_runs(self):
        p = subprocess.run([sys.executable, herd.__file__, "triage", "Fix a bug"], cwd=self.repos["code"],
                           capture_output=True, text=True)
        self.assertIn("route: fix", p.stdout)
