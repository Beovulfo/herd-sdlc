"""Tests for the launch material in launch/: post, sources, image generator, PNG.

  cd examples/suite && python3 -m unittest test_launch
"""
import json
import os
import re
import statistics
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

    def test_every_task_and_arm_appears(self):
        for (task, arm), data in arm_rows().items():
            self.assertIn(task, self.text)
        for label in ("Herd", "Plain Haiku", "Plain Sonnet", "Mean ± sd", "Fully correct", "$ per run", "Minutes"):
            self.assertIn(label, self.text)

    def test_one_dot_per_run_at_least_8px(self):
        svg = generated_svg()
        dots = re.findall(r'<circle cx="[\d.]+" cy="[\d.]+" r="([\d.]+)"', svg)
        runs = sum(len(d["runs"]) for d in arm_rows().values())
        self.assertEqual(len(dots), runs + 3)  # plus three legend dots
        self.assertTrue(all(float(r) * 2 >= 8 for r in dots))

    def test_colours_and_background(self):
        svg = generated_svg()
        for colour in ("#257de0", "#f47230", "#00b894", "#191919", "#666666", "#ffffff"):
            self.assertIn(colour, svg)

    def test_new_task_appears_with_its_arm_files(self):
        with tempfile.TemporaryDirectory() as d:
            for arm in ("haiku-herd", "haiku-plain", "sonnet-plain"):
                os.makedirs(os.path.join(d, "newtask", "arms"), exist_ok=True)
                data = {"task": "newtask", "arm": arm, "model": "m", "herd": None, "claude_code": "1",
                        "runs": [{"run": f"r{i}", "quality": 5 + i, "quality_max": 10, "fully_correct": False,
                                  "bad_inputs": 0, "bad_inputs_max": 1, "usd": 0.1, "minutes": 1.0}
                                 for i in range(3)]}
                with open(os.path.join(d, "newtask", "arms", f"arm-{arm}.json"), "w") as f:
                    json.dump(data, f)
            import importlib.util
            spec = importlib.util.spec_from_file_location("mk", GEN)
            mk = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mk)
            report, tasks = mk.load_arms(d)
            self.assertEqual(list(tasks), ["newtask"])
            self.assertIn("newtask", mk.svg(report, tasks, "20"))

    def test_other_json_in_arms_folders_is_skipped(self):
        self.assertNotIn("control", self.text)


class TestImageNumbers(unittest.TestCase):
    def test_every_arm_matches_report_py(self):
        text = re.sub(r"<[^>]+>", "|", generated_svg())
        files = [os.path.join(EXAMPLES, "bus-transfer", "arms", f"arm-{a}.json") for a in
                 ("haiku-herd", "haiku-plain", "sonnet-plain")]
        files += [os.path.join(EXAMPLES, "supermarket-route", "suite", "arms", f"arm-{a}.json") for a in
                  ("haiku-herd", "haiku-plain", "sonnet-plain")]
        r = subprocess.run([sys.executable, os.path.join(HERE, "report.py"), *files], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        rows = [[c.strip() for c in line.strip("|").split("|")] for line in r.stdout.splitlines()
                if line.startswith("| haiku") or line.startswith("| sonnet")]
        self.assertEqual(len(rows), 6)
        raw = arm_rows()
        for idx, c in enumerate(rows):
            n = int(c[1])
            task = "bus-transfer" if idx < 3 else "supermarket-route"
            q = [r["quality"] for r in raw[(task, c[0])]["runs"]]
            quality = f"{statistics.fmean(q):.1f} ± {statistics.stdev(q):.1f}"
            for want in (quality, "$" + c[7], c[8] + " min", c[5]):
                self.assertIn(want, text, want)
            self.assertIn(f"|{n}|", text.replace(" ", ""))


HARD = os.path.join(EXAMPLES, "swe-verified", "results")


def hard_rows(name):
    with open(os.path.join(HARD, name), encoding="utf-8") as f:
        return json.load(f)


def hard_numbers(arm):
    """Independent recount of resolved of 7 per run and $ per task for one arm of hard-0.18.1.json."""
    rows = [r for r in hard_rows("hard-0.18.1.json") if r["arm"] == arm]
    per_run = [sum("resolved=yes" in r["result"] for r in rows if r["name"].endswith(f"r{k:02d}")) for k in (1, 2, 3)]
    instances = {r["instance"] for r in rows}
    usd = statistics.fmean(r["usd"] for r in rows)
    return (f"{statistics.fmean(per_run):.1f} ± {statistics.stdev(per_run):.1f}", f"${usd:.3f}", len(instances))


class TestBugFixPanel(unittest.TestCase):
    @property
    def text(self):
        return re.sub(r"<[^>]+>", "|", generated_svg())

    def test_panel_numbers_match_results_files(self):
        text = self.text
        self.assertIn("Harder bug fixes", text)
        for arm in ("herd", "plain"):
            resolved, usd, n = hard_numbers(arm)
            self.assertEqual(n, 7)
            self.assertIn(resolved, text)
            self.assertIn(usd, text)
        self.assertIn("of 7", text)

    def test_panel_shows_sonnet_from_its_file(self):
        rows = hard_rows("hard-sonnet-5840.json")
        got = sum("resolved=yes" in r["result"] for r in rows)
        self.assertIn(f"{got} of {len(rows)}", self.text)
        self.assertIn("pytest-5840", self.text)

    def test_panel_follows_data_not_text(self):
        with tempfile.TemporaryDirectory() as d:
            import importlib.util
            spec = importlib.util.spec_from_file_location("mk2", GEN)
            mk = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mk)
            rows = hard_rows("hard-0.18.1.json")
            for r in rows:
                if r["arm"] == "herd":
                    r["result"] = r["result"].replace("resolved=yes", "resolved=no")
            p = os.path.join(d, "hard.json")
            with open(p, "w", encoding="utf-8") as f:
                json.dump(rows, f)
            panel = mk.hard_panel(p, os.path.join(HARD, "hard-sonnet-5840.json"))
            self.assertEqual(panel["herd"]["resolved"], "0.0 ± 0.0")

    def test_missing_or_broken_results_refused(self):
        with tempfile.TemporaryDirectory() as d:
            import importlib.util
            spec = importlib.util.spec_from_file_location("mk3", GEN)
            mk = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mk)
            bad = os.path.join(d, "bad.json")
            with open(bad, "w") as f:
                f.write("{not json")
            for path in (os.path.join(d, "none.json"), bad):
                with self.assertRaises(mk.Refused):
                    mk.hard_panel(path, os.path.join(HARD, "hard-sonnet-5840.json"))

    def test_row_missing_a_field_refused(self):
        r = run_gen("--hard", os.path.join(LAUNCH, "fixtures", "broken-hard.json"), "--out", os.devnull)
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertTrue(r.stderr.strip())
        self.assertNotIn("Traceback", r.stderr)

    def test_duplicate_run_names_refused(self):
        with tempfile.TemporaryDirectory() as d:
            import importlib.util
            spec = importlib.util.spec_from_file_location("mk4", GEN)
            mk = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mk)
            rows = hard_rows("hard-0.18.1.json")
            rows.append(dict(rows[0]))
            p = os.path.join(d, "dup.json")
            with open(p, "w", encoding="utf-8") as f:
                json.dump(rows, f)
            with self.assertRaises(mk.Refused):
                mk.hard_panel(p, os.path.join(HARD, "hard-sonnet-5840.json"))


class TestPostHardResult(unittest.TestCase):
    def test_post_states_hard_result(self):
        text = post()
        self.assertNotIn("not measured yet", text)
        self.assertIn("harder bug fixes", text.lower())
        self.assertIn("plain Sonnet", text)


class TestImageBrevity(unittest.TestCase):
    def texts(self):
        return [re.sub(r"<[^>]+>", "", t) for t in re.findall(r"<text[^>]*>.*?</text>", generated_svg())]

    def test_no_sentence_over_15_words(self):
        for t in self.texts():
            for sentence in re.split(r"[.!?:;](?:\s|$)", t):
                self.assertLessEqual(len(sentence.split()), 15, sentence)

    def test_at_most_two_caveat_lines(self):
        svg = generated_svg()
        last = re.findall(r'<text x="40" y="(\d+)"[^>]*font-size="15"', svg)
        self.assertEqual(len(last), 2)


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
