"""Tests for the launch material in launch/: post, sources, image generator, PNG.

  cd examples/suite && python3 -m unittest test_launch
"""
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
LAUNCH = os.path.join(HERE, "launch")
EXAMPLES = os.path.dirname(HERE)
SUITE_MD = os.path.join(EXAMPLES, "SUITE.md")
GEN = os.path.join(LAUNCH, "make_image.py")
SURVEY = ("Of 12 popular agent workflow repositories I checked on 2026-12-02, "
          "1 published a with and without result")


def read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def post():
    return read(os.path.join(LAUNCH, "linkedin.md"))


def numbers(text):
    return re.findall(r"(?<![\d.])\d+(?:\.\d+)?(?![\d.]*\d)", text)


def run_gen(*args):
    return subprocess.run([sys.executable, "-I", GEN, *args], capture_output=True, text=True, cwd=HERE)


def arm_rows():
    """Independent reader of the arm JSON files: {(task, arm): runs list}."""
    out = {}
    for task, sub in (("bus-transfer", "bus-transfer/arms"), ("supermarket-route", "supermarket-route/suite/arms")):
        for arm in ("haiku-herd", "haiku-plain", "sonnet-plain"):
            with open(os.path.join(EXAMPLES, sub, f"arm-{arm}.json"), encoding="utf-8") as f:
                out[(task, arm)] = json.load(f)
    return out


def generated_svg():
    with tempfile.TemporaryDirectory() as d:
        p = os.path.join(d, "s.svg")
        r = run_gen("--out", p)
        assert r.returncode == 0, r.stderr
        return read(p)


class TestPostNumbers(unittest.TestCase):
    def test_word_count(self):
        n = len(post().split())
        self.assertTrue(150 <= n <= 250, n)

    def test_plain_text(self):
        text = post()
        self.assertNotIn("—", text)
        self.assertNotIn("–", text)
        self.assertFalse(re.search("[\U0001F000-\U0001FFFF☀-➿]", text), "emoji")

    def test_every_number_is_in_suite(self):
        text = post()
        self.assertIn(SURVEY, text)
        rest = text.replace(SURVEY, "")
        suite_numbers = set(numbers(read(SUITE_MD)))
        found = numbers(rest)
        self.assertTrue(found)
        for n in found:
            self.assertIn(n, suite_numbers, f"{n} is not in SUITE.md")


class TestImage(unittest.TestCase):
    def test_generator_is_stdlib_only(self):
        import ast
        tree = ast.parse(read(GEN))
        mods = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                mods |= {a.name.split(".")[0] for a in node.names}
            elif isinstance(node, ast.ImportFrom) and node.module:
                mods.add(node.module.split(".")[0])
        self.assertTrue(mods <= set(sys.stdlib_module_names), mods)

    def test_svg_is_valid_xml_and_matches_stored(self):
        import xml.etree.ElementTree as ET
        svg = generated_svg()
        ET.fromstring(svg)
        self.assertEqual(svg, read(os.path.join(LAUNCH, "summary.svg")), "summary.svg is stale: rerun make_image.py")

    def test_png_exists(self):
        with open(os.path.join(LAUNCH, "summary.png"), "rb") as f:
            self.assertEqual(f.read(8), b"\x89PNG\r\n\x1a\n")


class TestImageContent(unittest.TestCase):
    @property
    def text(self):
        return re.sub(r"<[^>]+>", " ", generated_svg())

    def test_use_cases(self):
        for label in ("New program from a prompt", "Small bug fix", "Refactor", "Harder bug fix",
                      "Strengths", "Needs improvement"):
            self.assertIn(label, self.text)

    def test_harder_bug_fix_not_measured(self):
        self.assertIn("not measured yet", self.text)

    def test_new_program_numbers_match_arm_files(self):
        for (task, arm), data in arm_rows().items():
            runs = data["runs"]
            n = len(runs)
            full = sum(1 for r in runs if r["fully_correct"])
            usd = sum(r["usd"] for r in runs) / n
            mins = sum(r["minutes"] for r in runs) / n
            self.assertIn(task, self.text)
            self.assertIn(data["model"], self.text)
            line = f"{n} runs: {full} of {n} fully correct, ${usd:.3f}, {mins:.1f} min"
            self.assertIn(line, self.text, f"{task} {arm}")

    def test_small_task_numbers_match_suite(self):
        for token in ("5 of 5", "5 of 6", "$0.34", "$0.012", "$0.22", "6.4 min", "1.1 min", "4.0 min", "0.7 min"):
            self.assertIn(token, self.text)

    def test_generator_refuses_changed_numbers(self):
        # A changed table value must change the image: nothing is typed in the generator.
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "SUITE.md")
            text = read(SUITE_MD).replace("| Herd | 5 of 5 | 0.34 | 6.4 |", "| Herd | 5 of 5 | 0.35 | 6.4 |")
            self.assertNotEqual(text, read(SUITE_MD))
            with open(p, "w", encoding="utf-8") as f:
                f.write(text)
            os.symlink(os.path.join(EXAMPLES, "bus-transfer"), os.path.join(d, "bus-transfer"))
            os.symlink(os.path.join(EXAMPLES, "supermarket-route"), os.path.join(d, "supermarket-route"))
            out = os.path.join(d, "o.svg")
            r = run_gen("--suite", p, "--out", out)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertIn("$0.35", read(out))


class TestGeneratorErrors(unittest.TestCase):
    def check_refused(self, args):
        r = run_gen(*args)
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertTrue(r.stderr.strip())
        self.assertNotIn("Traceback", r.stderr)

    def test_missing_suite(self):
        self.check_refused(["--suite", "/nonexistent/SUITE.md", "--out", os.devnull])

    def test_empty_suite(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "SUITE.md")
            open(p, "w").close()
            self.check_refused(["--suite", p, "--out", os.devnull])

    def test_duplicate_arm_row(self):
        self.check_refused(["--suite", os.path.join(LAUNCH, "fixtures", "dup.md"), "--out", os.devnull])

    def test_broken_row(self):
        text = read(SUITE_MD).replace("| haiku-plain | 7 | 26.43 |", "| haiku-plain | seven | 26.43 |")
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "SUITE.md")
            with open(p, "w", encoding="utf-8") as f:
                f.write(text)
            self.check_refused(["--suite", p, "--out", os.devnull])


class TestSources(unittest.TestCase):
    PROJECTS = ("gstack", "superpowers", "pstack", "spec-kit", "BMAD-METHOD", "wshobson/agents", "SuperClaude",
                "aider", "everything-claude-code", "OpenSpec", "claude-task-master", "claude-flow/ruflo")

    def rows(self):
        out = []
        for line in read(os.path.join(LAUNCH, "sources.md")).splitlines():
            cells = [c.strip() for c in line.strip().strip("|").split("|")]
            if line.startswith("|") and len(cells) == 4 and cells[0] not in ("Project", "---"):
                out.append(cells)
        return out

    def test_twelve_rows_with_links(self):
        rows = self.rows()
        self.assertEqual(len(rows), 12)
        for project, url, answer, proof in rows:
            self.assertRegex(url, r"^https://github\.com/[\w.-]+/[\w.-]+$", project)
            self.assertIn(answer, ("yes", "no"))
            self.assertTrue(proof)
        for p in self.PROJECTS:
            self.assertTrue(any(r[0] == p for r in rows), p)

    def test_exactly_one_yes_with_quote(self):
        rows = self.rows()
        yes = [r for r in rows if r[2] == "yes"]
        self.assertEqual([r[0] for r in yes], ["gstack"])
        self.assertIn("22 of 84 chances as blocking (26.2%), against 3 of 84 (3.6%)", yes[0][3])

    def test_sources_say_what_and_when(self):
        text = read(os.path.join(LAUNCH, "sources.md"))
        self.assertIn("2026-12-02", text)
        self.assertIn("README", text)
        self.assertIn("file-tree keyword search", text)

    def test_post_states_survey_and_limit(self):
        text = post()
        self.assertIn(SURVEY, text)
        self.assertIn("README and file-name search", text)
        self.assertIn("can miss things", text)

    def test_post_names_no_project(self):
        low = post().lower()
        for p in self.PROJECTS + ("ruflo", "gstack-evals", "garry", "bmad", "superclaude"):
            self.assertNotIn(p.lower(), low, p)


class TestHonesty(unittest.TestCase):
    def test_post(self):
        text = post()
        self.assertIn("no better than plain", text)
        self.assertIn("small bug fixes and refactors", text)
        self.assertIn("about 20 times", text)
        self.assertIn("public", text)
        self.assertIn("rerun", text)
        self.assertIn("examples/", text)

    def test_image(self):
        svg = generated_svg()
        text = re.sub(r"<[^>]+>", " ", svg)
        self.assertIn("no better than plain", text)
        self.assertIn("about 20 times", text)
        self.assertIn("public and rerunnable", text)
        self.assertIn("examples/", text)

    def test_ratio_is_the_suite_claim(self):
        self.assertIn("costs about 20 times more", read(SUITE_MD))


if __name__ == "__main__":
    unittest.main()
