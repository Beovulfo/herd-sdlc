"""0.21.7: every sentence of a listed success criterion is held by a human criterion, and `Expected` lists count.

Found by the 0.21.3 and 0.21.4 bug-track runs on Haiku (12 of 14 `herd done` passes wrong on history). In herd-pr1
the request's `## Expected` list named the tricky cases in a second sentence ("does not flag output where some suite
did run tests (for example cargo's empty doc-test suite ...)"). The human criterion quoted only the first sentence of
that item, which 0.21.3 accepted, so the cases never got a check, and the hidden tests failed on them."""
import unittest

from scripts import herd

PR1 = """A check that runs zero tests counts as passing evidence

## Expected

- `herd verify` flags a check that exits 0 while running zero tests.
- Detection reads the runner's output (unittest, pytest, cargo, go). It does not flag output where some suite did
  run tests (for example cargo's empty doc-test suite after real tests).
- A failing check is not flagged as zero tests.
"""
FIRST = "Detection reads the runner's output (unittest, pytest, cargo, go)."
SECOND = ("It does not flag output where some suite did run tests (for example cargo's empty doc-test suite after "
          "real tests).")


def task(*texts, source="human"):
    return {"criteria": [{"id": f"C{i}", "text": t, "source": source, "check": f"c{i}"} for i, t in enumerate(texts, 1)]}


class Sentences(unittest.TestCase):
    def test_an_expected_list_is_read_like_success_criteria(self):
        self.assertEqual(len(herd.request_items(PR1)), 3)
        for heading in ("## Expected behaviour", "**Expected behavior:**", "### Expected result", "Expected:"):
            self.assertEqual(herd.request_items(f"{heading}\n- one\n"), ["one"], heading)
        self.assertEqual(herd.request_items("## Expectations\n- one\n"), [])

    def test_a_bug_reports_environment_section_is_not_criteria(self):
        report = ("**Expected behavior**\nNo entries should be shown.\n\n{}\n\n- OS: Mac\n- Python version: 3.9.1\n")
        for section in ("**Your project**\nNo\n\n**Environment info**", "**Environment info**", "**Environment**:",
                        "Environment:", "## Environment", "**Screenshots**\nNo", "**Additional context**"):
            self.assertEqual(herd.request_items(report.format(section)), [], section)

    def test_stated_behaviour_near_report_sections_still_counts(self):
        cases = ("**Expected behavior**\n- one\n- two\n\n**Environment info**\n- OS: Mac\n",
                 "**Environment info**\n- OS: Mac\n\n**Expected behavior**\n- one\n- two\n",
                 "**Expected behavior**\nNone.\n\n**Environment info**\n- OS: Mac\n\n**Success criteria**\n- one\n- two\n",
                 "**Expected behavior**\n**All of these hold**\n- one\n- two\n",  # an unknown line is an intro
                 "**Expected behavior**\nThe environment is kept:\n- one\n- two\n",
                 "## Success criteria\nEnvironment:\n- one\n- two\n")  # the human's own list keeps every item
        for request in cases:
            self.assertEqual(herd.request_items(request), ["one", "two"], request)
        self.assertEqual(herd.request_items("**Expected behavior**\n- one\n- OS: Mac shows the menu\n"),
                         ["one", "OS: Mac shows the menu"])

    def test_a_quote_of_the_first_sentence_only_leaves_the_second_uncovered(self):
        crit = ("`herd verify` flags a check that exits 0 while running zero tests", FIRST,
                "A failing check is not flagged as zero tests")
        self.assertEqual(herd.request_uncovered(task(*crit), PR1), [SECOND])

    def test_each_sentence_held_somewhere_covers_the_item(self):
        crit = ("`herd verify` flags a check that exits 0 while running zero tests", FIRST, SECOND,
                "A failing check is not flagged as zero tests")
        self.assertEqual(herd.request_uncovered(task(*crit), PR1), [])
        joined = ("`herd verify` flags a check that exits 0 while running zero tests", FIRST + " " + SECOND,
                  "A failing check is not flagged as zero tests")
        self.assertEqual(herd.request_uncovered(task(*joined), PR1), [])  # one criterion may hold both

    def test_agent_proposed_criteria_and_a_human_change_note(self):
        crit = ("`herd verify` flags a check that exits 0 while running zero tests", FIRST,
                "A failing check is not flagged as zero tests")
        self.assertEqual(herd.request_uncovered(task(*crit[:2]) | {"criteria": task(*crit[:2])["criteria"]
                                                + task(SECOND, source="agent-proposed")["criteria"]}, PR1),
                         [SECOND, "A failing check is not flagged as zero tests."])
        note = {"kind": "human-change", "text": "the human dropped: " + SECOND}
        self.assertEqual(herd.request_uncovered(task(*crit), PR1, [note]), [])

    def test_sentences_split_only_before_a_new_sentence(self):
        self.assertEqual(herd.item_sentences("Use e.g. herd.py here. Then stop! Is it? yes. check: `x`"),
                         ["Use e.g. herd.py here.", "Then stop!", "Is it? yes."])
        self.assertEqual(herd.item_sentences("check: only a check"), [])



class NaCount(unittest.TestCase):
    """The report counts the attacks marked n/a: in herd-50 all six were, in pr1 five, and the report hid it."""

    def test_the_count_is_shown_only_when_an_attack_is_na(self):
        notes = [{"kind": "tried"}] * 6
        na = [{"attack": a, "status": "na", "text": "n/a: none"} for a in list(herd.ATTACKS)[:4]]
        line = herd._attack_line(notes, na)
        self.assertTrue(line.startswith("Adversarial pass: 6 attempts recorded, 4 of 6 attacks n/a;"), line)
        ran = [{"attack": "bad-input", "status": "passing", "check": "x"}]
        self.assertNotIn("n/a", herd._attack_line(notes, ran).split(";")[0])


if __name__ == "__main__":
    unittest.main()
