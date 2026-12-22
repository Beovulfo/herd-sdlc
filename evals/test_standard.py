"""suite.py run --standard: bug-fix cases on Herd's standard route instead of the fix route."""
import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

from evals import suite
from evals.runs import Run

ROOT = Path(__file__).resolve().parent.parent


def call(*argv):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = suite.main(["run", "--runs", "1", "--dry-run", *argv])
    return code, out.getvalue(), err.getvalue()


class TestStandard(unittest.TestCase):
    CASE = ("--block", "swe-bench", "--instances", "pytest-dev__pytest-7324")

    def test_records_go_to_their_own_file_with_the_higher_estimate(self):
        code, out, err = call(*self.CASE, "--herd-tag", "HEAD", "--standard")
        self.assertEqual(code, 0, err)
        self.assertIn("suite-swe-bench-claude-haiku-5-5-standard.jsonl", out)
        self.assertIn("about 0.35 USD", out)
        code, out, err = call(*self.CASE, "--herd-tag", "HEAD")
        self.assertEqual(code, 0, err)
        self.assertNotIn("-standard.jsonl", out)
        self.assertIn("about 0.10 USD", out)

    def test_refused_without_herd_or_on_the_behaviour_block(self):
        for argv in (self.CASE, ("--block", "behaviour", "--herd-tag", "HEAD")):
            code, _, err = call(*argv, "--standard")
            self.assertEqual(code, 2)
            self.assertIn("--standard needs --herd-tag", err)

    def test_routes_come_from_the_task_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            tasks = Path(tmp) / "work" / ".herd" / "tasks"
            for slug, toml, design in (("a", 'goal = "g"\n', {"model": "claude-sonnet-5-5"}),
                                       ("b", 'route = "fix"\ngoal = "g"\n', None)):
                (tasks / slug).mkdir(parents=True)
                (tasks / slug / "task.toml").write_text(toml)
                if design:
                    (tasks / slug / "design.json").write_text(json.dumps(design))
            log = Path(tmp) / "run-1.jsonl"
            log.write_text("")
            self.assertEqual(suite.routes(Run(log, Path(tmp) / "work")),
                             {"a": {"route": "standard", "design": "claude-sonnet-5-5"},
                              "b": {"route": "fix", "design": None}})

    def test_the_note_adds_no_success_criteria(self):
        scripts = str(ROOT / "plugin" / "scripts")
        sys.path.insert(0, scripts)
        try:
            import herd
        finally:
            sys.path.remove(scripts)
        prompts = sorted(ROOT.glob("examples/swe-verified/prompts/*.md")) + sorted(
            ROOT.glob("examples/herd-history/prompts/*.md"))
        self.assertGreater(len(prompts), 60)
        for p in prompts:
            text = p.read_text().rstrip()
            for read in (herd.request_items, herd.spec_items):
                self.assertEqual(read(text + suite.STANDARD_NOTE), read(text), p.name)
