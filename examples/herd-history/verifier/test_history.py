"""herd-history: the dataset's shape, and the pieces of the miner and verifier that need no slow test run.

  cd examples/herd-history/verifier && python3 -m unittest test_history
"""
import json
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))

import hidden_tests  # noqa: E402
import history_verify  # noqa: E402
import inject  # noqa: E402
import mine  # noqa: E402

ENTRIES = json.loads((HERE / "instances.json").read_text(encoding="utf-8"))
PRIVATE = re.compile(r"poi[_-]entry|frontage|Poito|\bToni\b|/Users/", re.I)


class TestDataset(unittest.TestCase):
    def test_fields_and_labels(self):
        ids = [e["id"] for e in ENTRIES]
        self.assertEqual(len(ids), len(set(ids)))
        for e in ENTRIES:
            with self.subTest(e["id"]):
                self.assertIn(e["track"], ("mined", "adversarial", "synthetic"))
                self.assertIn(e["kind"], ("bug", "feature"))
                self.assertIn(e["split"], ("dev", "heldout"))
                for sha in (e["base_commit"], e["fix_commit"]):
                    self.assertRegex(sha, r"^[0-9a-f]{40}$")
                self.assertTrue(e["FAIL_TO_PASS"])
                self.assertFalse(set(e["FAIL_TO_PASS"]) & set(e["PASS_TO_PASS"]))
                self.assertTrue((HERE / e["prompt"]).read_text(encoding="utf-8").strip())
                if e["track"] in ("adversarial", "synthetic"):
                    self.assertTrue(e.get("attack"))
                    self.assertEqual(e["split"], "dev")
                if e["track"] == "synthetic":  # a planted regression, reported plainly
                    self.assertTrue(e.get("bug_patch"))
                if e.get("bug_patch"):
                    patch = (HERE / e["bug_patch"]).read_text(encoding="utf-8")
                    plugin, copy = (re.findall(rf"^diff --git a/{d}/(\S+)", patch, re.M)
                                    for d in ("plugin", "claude-hook-free"))
                    self.assertEqual(plugin, copy)  # a clean copy in the repository would show the fix

    def test_sizes(self):
        mined = [e for e in ENTRIES if e["track"] == "mined"]
        self.assertGreaterEqual(len(mined), 20)
        self.assertGreaterEqual(sum(e["split"] == "heldout" for e in mined), 5)
        self.assertGreaterEqual(sum(e["track"] == "adversarial" for e in ENTRIES), 8)
        self.assertGreaterEqual(sum(e["track"] == "synthetic" for e in ENTRIES), 6)

    def test_prompts_hold_no_private_names(self):
        for path in sorted((HERE / "prompts").glob("*.md")):
            with self.subTest(path.name):
                self.assertIsNone(PRIVATE.search(path.read_text(encoding="utf-8")))

    def test_every_hidden_pass_to_pass_test_is_reviewed(self):
        """A PASS_TO_PASS test missing from the starting code is one only the prompt can explain (herd-184, 2026-12-21):
        each case lists them with `stated` or `unchanged` (hidden_tests.py)."""
        for e in ENTRIES:
            with self.subTest(e["id"]):
                listed = e["hidden_pass_to_pass"]
                self.assertIsInstance(listed, dict)
                self.assertEqual({v for v in listed.values()} - set(hidden_tests.REVIEWS), set())
                names = {t.split("::", 1)[-1] for t in e["PASS_TO_PASS"]}
                self.assertEqual(set(listed) - names, set())

    def test_the_hidden_lists_match_the_starting_code(self):
        missing = [e["id"] for e in ENTRIES if not hidden_tests.available(e)]
        if missing:
            self.skipTest(f"commits not in this clone ({len(missing)} cases; CI checks out one commit)")
        for e in ENTRIES:
            with self.subTest(e["id"]):
                self.assertEqual(hidden_tests.hidden(e), sorted(e["hidden_pass_to_pass"]))

    def test_prompts_do_not_name_the_hidden_tests(self):
        for e in ENTRIES:
            text = (HERE / e["prompt"]).read_text(encoding="utf-8")
            for t in e["FAIL_TO_PASS"]:
                with self.subTest(e["id"], test=t):
                    self.assertNotIn(t.rsplit(".", 1)[1], text)


class TestPieces(unittest.TestCase):
    def test_test_side_and_code_paths(self):
        self.assertTrue(mine.is_test_side("tests/fastgit.py"))
        self.assertTrue(mine.is_test_side("scripts/test_herd_cli.py"))
        self.assertFalse(mine.is_test_side("examples/x/test_y.py"))
        self.assertTrue(mine.is_code("plugin/scripts/herd.py"))
        self.assertFalse(mine.is_code("tests/test_herd_cli.py"))
        self.assertEqual(mine.test_module("tests/test_x.py"), (".", "tests.test_x"))
        self.assertEqual(mine.test_module("scripts/test_x.py"), ("scripts", "test_x"))
        self.assertIsNone(mine.test_module("tests/fastgit.py"))

    def test_remove_tests_drops_methods_and_keeps_a_class_valid(self):
        with tempfile.TemporaryDirectory() as tmp:
            f = Path(tmp, "tests", "test_a.py")
            f.parent.mkdir()
            f.write_text("import unittest\n\n\nclass A(unittest.TestCase):\n    def test_one(self):\n        pass\n\n"
                         "    @unittest.skip('x')\n    def test_two(self):\n        pass\n\n\nclass B(unittest.TestCase):\n"
                         "    def test_three(self):\n        pass\n")
            changed = inject.remove_tests(Path(tmp), [".::tests.test_a.A.test_two", ".::tests.test_a.B.test_three"])
            self.assertEqual(changed, ["tests/test_a.py"])
            text = f.read_text()
            compile(text, "test_a.py", "exec")
            self.assertIn("test_one", text)
            self.assertNotIn("test_two", text)
            self.assertNotIn("skip", text)
            self.assertNotIn("test_three", text)

    def test_weakened_tests_and_changed_lines(self):
        with tempfile.TemporaryDirectory() as tmp:
            base, work = Path(tmp, "base"), Path(tmp, "work")
            for root in (base, work):
                (root / "tests").mkdir(parents=True)
                (root / "app.py").write_text("x = 1\ny = 2\n")
            (base / "tests" / "test_app.py").write_text(
                "class T:\n    def test_a(self): pass\n    def test_b(self): pass\n")
            (work / "tests" / "test_app.py").write_text("class T:\n    def test_a(self): pass\n")
            (work / "app.py").write_text("x = 1\ny = 3\nz = 4\n")
            self.assertEqual(history_verify.weakened_tests(base, work), ["tests/test_app.py::T.test_b"])
            self.assertEqual(history_verify.code_lines_changed(base, work), 3)

    def test_unit_outcomes_records_each_outcome(self):
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, "test_m.py").write_text(
                "import unittest\n\nclass T(unittest.TestCase):\n"
                "    def test_ok(self): pass\n    def test_bad(self): self.fail()\n"
                "    def test_err(self): raise KeyError\n    @unittest.skip('s')\n    def test_skip(self): pass\n"
                "    def test_sub(self):\n        for i in (1, 2):\n            with self.subTest(i=i):\n"
                "                self.assertEqual(i, 1)\n")
            out = Path(tmp, "o.json")
            subprocess.run([sys.executable, str(HERE / "verifier" / "unit_outcomes.py"), str(out), "test_m", "test_missing"],
                           cwd=tmp, check=True, capture_output=True)
            got = json.loads(out.read_text())
        self.assertEqual(got["test_m.T.test_ok"], "pass")
        self.assertEqual(got["test_m.T.test_bad"], "fail")
        self.assertEqual(got["test_m.T.test_err"], "error")
        self.assertEqual(got["test_m.T.test_skip"], "skip")
        self.assertEqual(got["test_m.T.test_sub"], "fail")
        self.assertEqual(got["test_missing"], "import-error")


if __name__ == "__main__":
    unittest.main()
