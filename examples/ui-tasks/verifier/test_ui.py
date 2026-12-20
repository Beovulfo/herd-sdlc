"""ui-tasks: the instances, the skeleton commits, and (when node and playwright are installed) the hidden checks
against the reference solutions and the skeletons.

  cd examples/ui-tasks/verifier && python3 -m unittest test_ui
"""
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))

import prefetch  # noqa: E402
import ui_verify  # noqa: E402

ENTRIES = json.loads((HERE / "instances.json").read_text(encoding="utf-8"))


def browser_ready():
    if not shutil.which("node"):
        return False
    r = subprocess.run(["node", "-e", "require('playwright')"], capture_output=True)
    return r.returncode == 0


class TestInstances(unittest.TestCase):
    def test_each_instance_has_a_prompt_skeleton_reference_and_checks(self):
        checks = (HERE / "verifier" / "ui_checks.cjs").read_text()
        for e in ENTRIES:
            with self.subTest(e["id"]):
                self.assertTrue((HERE / e["prompt"]).read_text().strip())
                self.assertTrue((HERE / "skeletons" / e["id"] / "index.html").is_file())
                self.assertTrue((HERE / "verifier" / "reference" / e["id"] / "index.html").is_file())
                self.assertIn(f'"{e["id"]}": [', checks)

    def test_skeleton_commits_match_base_commit(self):
        for e in ENTRIES:
            with self.subTest(e["id"]), tempfile.TemporaryDirectory() as tmp:
                subprocess.run(["git", "init", "-q", "--bare", tmp], check=True)
                self.assertEqual(prefetch.skeleton_commit(e["id"], Path(tmp)), e["base_commit"])


@unittest.skipUnless(browser_ready(), "needs node and the playwright package")
class TestChecks(unittest.TestCase):
    def test_reference_passes_every_check_and_skeleton_none(self):
        for e in ENTRIES:
            with self.subTest(e["id"]):
                gold = ui_verify.score(e["id"], HERE / "verifier" / "reference" / e["id"])
                self.assertTrue(gold["resolved"], gold["failing"])
                bare = ui_verify.score(e["id"], HERE / "skeletons" / e["id"])
                self.assertEqual(bare["fail_to_pass"][0], 0)


if __name__ == "__main__":
    unittest.main()
