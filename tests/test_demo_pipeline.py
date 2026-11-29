"""assets/demo/make_demo.py: today's step labels, and one clear refusal for bad input (issue #203)."""
import json
import runpy
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "assets" / "demo" / "make_demo.py"
GOOD = [[0, "goal", "a"], [1, "criteria", "b"], [2, "criteria", "end"]]


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)

    def run_script(self, *args):
        return subprocess.run([sys.executable, str(SCRIPT), *map(str, args)], capture_output=True, text=True, cwd=self.dir)

    def build(self, doc, video=True):
        """Run on a phases document (a string is written as it is) and an empty stand-in video."""
        (self.dir / "p.json").write_text(doc if isinstance(doc, str) else json.dumps(doc))
        if video:
            (self.dir / "v.mp4").write_bytes(b"")
        return self.run_script("v.mp4", "p.json", "out.gif")

    def refused(self, result, word):
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertEqual(len(result.stderr.strip().splitlines()), 1, result.stderr)
        self.assertIn(word, result.stderr)
        self.assertNotIn("Traceback", result.stderr)
        self.assertFalse((self.dir / "out.gif").exists())


class TestHelp(Base):
    def test_help_exits_zero_and_shows_usage(self):
        for flag in ("--help", "-h"):
            r = self.run_script(flag)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertIn("make_demo.py demo.mp4", r.stdout)


class TestBadInput(Base):
    def test_wrong_argument_count(self):
        for args in ((), ("a",), ("a", "b"), ("a", "b", "c", "d")):
            r = self.run_script(*args)
            self.assertEqual(r.returncode, 2)
            self.assertIn("usage", r.stderr.lower())
            self.assertNotIn("Traceback", r.stderr)

    def test_missing_files(self):
        self.refused(self.build({"phases": GOOD}, video=False), "v.mp4")
        (self.dir / "v.mp4").write_bytes(b"")
        self.refused(self.run_script("v.mp4", "absent.json", "out.gif"), "absent.json")
        self.refused(self.run_script("v.mp4", ".", "out.gif"), "make_demo")

    def test_malformed_documents(self):
        for doc in ("", "{", "[]", {}, {"phases": 3}, {"phases": []}, {"phases": GOOD[:1]}):
            with self.subTest(doc=doc):
                self.refused(self.build(doc), "p.json")

    def test_empty_video_is_one_line_not_a_traceback(self):
        self.refused(self.build({"phases": GOOD}), "ffmpeg")


class TestOneBadPart(Base):
    def test_one_broken_entry_or_mask_fails_the_whole_build(self):
        for bad in ([1], [1, "criteria"], ["1", "criteria", "x"], [1, "intake", "x"], [1, ["goal"], "x"],
                    [1, "criteria", 5], "x", None,
                    [10**400, "criteria", "x"], [float("nan"), "criteria", "x"], [1, "criteria", "\ud800"], [1, "criteria", "\x00"]):
            with self.subTest(bad=bad):
                self.refused(self.build({"phases": [GOOD[0], bad, GOOD[2]]}), "phase 2")
        for mask in ([1, 2, 3], [1, 2, 3, "4"], 7, [2, 1, 0, 5], [1, 2, 9, 3], [1, 2, 3, 9, 5], [1, 2, 3, 9, 50, 40]):
            with self.subTest(mask=mask):
                self.refused(self.build({"phases": GOOD, "masks": [mask]}), "mask 1")
        self.refused(self.build({"phases": GOOD, "masks": 4}), "masks")


class TestCollision(Base):
    def test_two_captions_at_one_time_or_going_back_are_refused(self):
        for second in (0, -1):
            self.refused(self.build({"phases": [GOOD[0], [second, "criteria", "b"], GOOD[2]]}), "phase 2")


class TestNothingValidIsRefused(Base):
    def test_valid_documents_get_as_far_as_ffmpeg(self):
        steps = runpy.run_path(str(SCRIPT), run_name="x")["STEPS"]
        docs = [{"phases": [[i, k, "c"] for i, (k, _) in enumerate(steps)]},
                {"phases": [[0.5, "goal", ""], [0.6, "goal", "end"]], "masks": []},
                {"_note": "x", "phases": GOOD, "masks": [[0, 1.5, 10, 20], [0, 1, 10, 20, 100, 200]]}]
        for doc in docs:
            with self.subTest(doc=doc):
                self.refused(self.build(doc), "ffmpeg")


class TestLabels(unittest.TestCase):
    def test_steps_are_todays(self):
        steps = runpy.run_path(str(SCRIPT), run_name="x")["STEPS"]
        self.assertEqual([label.lower() for _, label in steps],
                         ["goal", "criteria", "second look", "hand-solved case", "attacks", "red", "build", "verify",
                          "done", "pull request"])

    def test_committed_phases_use_every_step_in_order(self):
        keys = [k for k, _ in runpy.run_path(str(SCRIPT), run_name="x")["STEPS"]]
        phases = json.loads((SCRIPT.parent / "phases.json").read_text())["phases"][:-1]
        seen = [keys.index(p[1]) for p in phases]
        self.assertEqual(seen, sorted(seen))
        self.assertEqual(set(seen), set(range(len(keys))))


if __name__ == "__main__":
    unittest.main()
