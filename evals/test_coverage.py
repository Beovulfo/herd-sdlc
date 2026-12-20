"""evals/coverage.py: the hidden-tests bullets of a prompt, and how many of them a run's criteria name."""
import io
import json
import shutil
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from evals import coverage, stored

PROMPT = """# Bug

Some text with `herd init`.

## Behaviour the hidden tests check (added for the eval)

- Scope for the eval: only the code.
- `herd verify --red` exits 1 and says
  `red first not met: C1 ran zero tests`.
- A file with no tests does not fail the added tests rule.

## Harness note

- not a bullet of the section
"""


def tasks(*criteria):
    return {"t": {"task": {"criteria": [{"id": f"C{i}", "text": t, "check": c} for i, (t, c) in enumerate(criteria)]}}}


class Bullets(unittest.TestCase):
    def test_bullets_join_lines_skip_scope_and_stop_at_the_next_heading(self):
        self.assertEqual(coverage.bullets(PROMPT), [
            "`herd verify --red` exits 1 and says `red first not met: C1 ran zero tests`.",
            "A file with no tests does not fail the added tests rule."])

    def test_a_prompt_without_the_section_has_no_bullets_and_no_coverage(self):
        self.assertEqual(coverage.bullets("# Bug\n\n- a list item\n"), [])
        self.assertIsNone(coverage.coverage("# Bug\n", tasks(("x", "y"))))

    def test_anchors_are_literals_and_content_words(self):
        lits, words = coverage.anchors("`herd done` refuses `ab` when the file fails")
        self.assertEqual(lits, ["herd done"])
        self.assertEqual(words, ["refuses", "file", "fails"])


class Covered(unittest.TestCase):
    def test_half_of_the_literals_or_half_of_the_words_cover_a_bullet(self):
        corpus = coverage.criteria_text(tasks(("herd verify --red exits 1 on a zero-test check", "python3 -m unittest")))
        hit, lf, lt, _, _ = coverage.covered(coverage.bullets(PROMPT)[0], corpus)
        self.assertEqual((hit, lf, lt), (True, 1, 2))
        self.assertFalse(coverage.covered(coverage.bullets(PROMPT)[1], corpus)[0])
        corpus = coverage.criteria_text(tasks(("a file with no tests passes the added rule", "true")))
        self.assertTrue(coverage.covered(coverage.bullets(PROMPT)[1], corpus)[0])

    def test_quotes_case_and_checks_do_not_matter(self):
        corpus = coverage.criteria_text(tasks(("C1", "grep 'RED FIRST NOT MET: c1 ran zero tests' out.txt")))
        self.assertTrue(coverage.covered(coverage.bullets(PROMPT)[0], corpus)[0])

    def test_no_criteria_cover_nothing(self):
        got = coverage.coverage(PROMPT, {})
        self.assertEqual(got[:2], (0, 2))
        self.assertEqual(coverage.coverage(PROMPT, {"t": {"task": None}})[:2], (0, 2))


class InStored(unittest.TestCase):
    def test_stored_writes_coverage_for_a_history_case_with_bullets(self):
        case = "herd-118-verify-red-exit"
        self.assertTrue(coverage.bullets(stored.prompts()[case]))
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp, "root")
            shutil.copytree(Path(stored.HERE, "task_init", "recorded", "good"), root / case)
            shutil.copytree(Path(stored.HERE, "task_init", "recorded", "good"), root / "not-a-case")
            out = Path(tmp, "out")
            with redirect_stdout(io.StringIO()):
                self.assertEqual(stored.main([str(root), "--herd-version", "1.0.0", "--out", str(out)]), 0)
            rows = json.loads((out / "coverage.json").read_text())
            self.assertEqual([r["case"] for r in rows], [case])
            self.assertIn("## Criteria coverage", (out / "README.md").read_text())


if __name__ == "__main__":
    unittest.main()
