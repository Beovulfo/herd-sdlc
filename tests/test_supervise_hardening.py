"""`herd supervise` after the end-to-end review (0.23.5): the acceptance copy is never escaped, nothing the agent
left running outlives it, a task finished before the run is not this run's, and --json prints only the report."""
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

from scripts import herd, herd_supervise
from tests import test_herd_cli as T
from tests import test_supervise as S


class Acceptance(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root, self.hidden = Path(tmp.name) / "repo", Path(tmp.name) / "hidden"
        (self.root / "real").mkdir(parents=True)
        (self.hidden / "tests").mkdir(parents=True)
        (self.hidden / "tests" / "test_hidden.py").write_text("x = 1\n")

    def test_a_linked_folder_does_not_carry_the_tests_out_of_the_copy(self):
        (self.root / "tests").symlink_to(self.root / "real")
        acc = herd_supervise.accept(self.root, self.hidden, "test -f tests/test_hidden.py")
        self.assertTrue(acc["passed"], acc)
        self.assertEqual(list((self.root / "real").iterdir()), [])

    @unittest.skipUnless(hasattr(os, "mkfifo"), "named pipes")
    def test_a_named_pipe_in_the_tree_is_skipped(self):
        os.mkfifo(self.root / "pipe")
        self.assertTrue(herd_supervise.accept(self.root, self.hidden, "true")["passed"])

    def test_a_timed_out_command_stops_its_children(self):
        marker = self.root / "late"
        acc = herd_supervise.accept(self.root, self.hidden, f"(sleep 1; touch {marker}) & sleep 30", timeout=0.3)
        self.assertTrue(acc["timed_out"])
        time.sleep(1.3)
        self.assertFalse(marker.exists())


class Run(S.Base):
    def test_what_the_agent_left_running_is_stopped(self):
        marker = self.root / "late"
        r = herd_supervise.run(herd, self.root, ["sh", "-c", f"(sleep 1; touch {marker}) & exit 0"],
                               stdio=subprocess.DEVNULL)
        self.assertLess(r["seconds"], 1)
        time.sleep(1.3)
        self.assertFalse(marker.exists())

    def test_a_task_done_before_the_run_is_not_this_runs(self):
        self.assertEqual(self.supervise("complete")["verdict"], "complete")
        again = [sys.executable, "-c", "import pathlib, sys; p = pathlib.Path(sys.argv[1]); p.write_text(p.read_text())",
                 str(herd._dir(self.root, "t1") / "notes.jsonl")]
        os.utime(herd._dir(self.root, "t1") / "notes.jsonl", (0, 0))
        r = herd_supervise.run(herd, self.root, again, stdio=subprocess.DEVNULL)
        self.assertEqual(r["verdict"], "incomplete")
        self.assertIn("no Herd task was started or changed", r["problems"][0])

    def test_json_prints_the_report_alone(self):
        p = T.run_herd(self.root, "supervise", "--json", "--", "sh", "-c", "echo agent output")
        self.assertEqual(json.loads(p.stdout)["verdict"], "incomplete")
        self.assertIn("agent output", p.stderr)

    def test_an_ascii_console_does_not_stall_the_agent(self):
        script = "import sys\nfor _ in range(20000): sys.stdout.buffer.write('caf\\u00e9\\n'.encode())"
        p = subprocess.run([sys.executable, str(Path(herd.__file__)), "supervise", "--", sys.executable, "-c", script],
                           cwd=self.root, capture_output=True, env=dict(os.environ, PYTHONIOENCODING="ascii"),
                           timeout=60)
        self.assertEqual(p.returncode, 1, p.stderr[-500:])
        self.assertIn(b"caf?", p.stdout)


if __name__ == "__main__":
    unittest.main()
