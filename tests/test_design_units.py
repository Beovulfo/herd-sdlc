"""Design guidance pins down the unit of output, threshold spread, and full herd commands."""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PLUGIN = ROOT / "plugin"
BRIEF_SRC = (PLUGIN / "scripts/herd.py").read_text()
CRITERIA = (PLUGIN / "skills/criteria/SKILL.md").read_text()
RUN = (PLUGIN / "skills/run/SKILL.md").read_text()

# The new sentences, each a fragment that must appear in its file.
NEW_TEXT = {
    "brief": (BRIEF_SRC, "what one of them is"),
    "criteria unit": (CRITERIA, "what one unit is"),
    "criteria spread": (CRITERIA, "real spread of values"),
    "run": (RUN, "never stored in a shell variable"),
}
DOMAIN = re.compile(r"\b(grids?|cells?|picks?|routes?|stores?|shops?|supermarkets?|aisles?|shelf|shelves)\b", re.I)


class TestDesignUnits(unittest.TestCase):
    def test_each_new_sentence_present(self):
        for name, (text, frag) in NEW_TEXT.items():
            self.assertIn(frag, text, name)

    def test_brief_asks_for_unit_and_every_case(self):
        self.assertRegex(BRIEF_SRC, r"steps, events, lines, records or state")
        self.assertIn("not only in `coverage`", BRIEF_SRC)

    def test_criteria_skill_threshold_rule(self):
        self.assertRegex(CRITERIA, r"threshold.*never pass|never pass.*threshold")

    def test_no_domain_words_in_new_text(self):
        for name, (text, frag) in NEW_TEXT.items():
            line = next(ln for ln in text.splitlines() if frag in ln)
            self.assertIsNone(DOMAIN.search(line), (name, line))


if __name__ == "__main__":
    unittest.main()
