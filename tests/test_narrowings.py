"""Issue #216: `narrowings` in task.toml, the quote check, and 'Limits the design adds'."""
import json
import random
import unittest
from pathlib import Path

from tests.test_herd_cli import SKILLS, Base, herd, run_herd

REQUEST = "Read the list of products (id:short name).\nPrint one line per product."
HEADING = "## Limits the design adds"
CRITERIA = '\n[[criteria]]\nid = "C1"\ntext = "t"\nsource = "agent-proposed"\ncheck = "test -n x && python3 -c 1"\n'
BUDGET = 'test_budget = "t"\nknown_limits = "k"\ninputs = []\n'


class Narrow(Base):
    def make(self, narrowings, request=REQUEST, attacks=False):
        herd.init_task(self.root, "t1", "Add a greeting", request=request)
        self.write(narrowings)
        if attacks:
            self.attacks()

    def write(self, narrowings):
        (self.root / ".herd/tasks/t1/task.toml").write_text(f'goal = "g"\n{BUDGET}{narrowings}\n{CRITERIA}')

    def check(self):
        p = run_herd(self.root, "check")
        self.assertNotIn("Traceback", p.stderr)
        return p.returncode, p.stdout + p.stderr


def entry(limit, quote=None):
    return f"[[narrowings]]\nlimit = {json.dumps(limit)}\n" + ("" if quote is None else f"quote = {json.dumps(quote)}\n")


class TestCheck(Narrow):
    def test_missing_key(self):
        self.make("")
        rc, out = self.check()
        self.assertEqual(rc, 1, out)
        self.assertIn("narrowings", out)

    def test_empty_list(self):
        self.make("narrowings = []")
        self.assertEqual(self.check()[0], 0)

    def test_quote_not_in_request(self):
        self.make(entry("id an integer", "an integer id"))
        rc, out = self.check()
        self.assertEqual(rc, 1, out)
        self.assertIn("id an integer", out)

    def test_quote_is_exact(self):
        self.make(entry("x", "Id:Short Name"))
        self.assertEqual(self.check()[0], 1)

    def test_valid_quote_across_lines_and_no_quote(self):
        self.make(entry("one line each", "(id:short name).\nPrint one line") + entry("id an integer"))
        self.assertEqual(self.check()[0], 0)

    def test_bad_shapes(self):
        for bad in ('narrowings = "none"', 'narrowings = ["id an integer"]', 'narrowings = [{quote = "id"}]',
                    'narrowings = [{limit = " "}]', 'narrowings = [{limit = 3}]',
                    'narrowings = [{limit = "x", quote = 3}]', 'narrowings = [{limit = "x", quote = ""}]',
                    'narrowings = [{limit = "x", qoute = "id"}]'):
            with self.subTest(bad):
                if (self.root / ".herd/tasks/t1").exists():
                    self.write(bad)
                else:
                    self.make(bad)
                rc, out = self.check()
                self.assertEqual(rc, 1, out)
                self.assertIn("narrowings", out)

    def test_one_bad_entry_among_good(self):
        self.make(entry("good", "id:short name") + entry("bad one", "nowhere"))
        rc, out = self.check()
        self.assertEqual(rc, 1)
        self.assertIn("bad one", out)

    def test_quote_without_a_stored_request(self):
        self.make(entry("x", "id"), request=None)
        self.assertEqual(self.check()[0], 1)

    def test_quick_route_needs_no_list(self):
        herd.init_task(self.root, "t1", "g", quick_check="python3 -c 1")
        self.assertEqual(self.check()[0], 0)

    def test_generated_quotes_agree_with_separate_code(self):
        rng = random.Random(216)
        self.make("narrowings = []")
        for i in range(60):
            a, b = sorted(rng.sample(range(len(REQUEST) + 1), 2))
            quote = REQUEST[a:b]
            if i % 2:
                at = rng.randrange(len(quote))
                quote = quote[:at] + rng.choice("qzXJ_7") + quote[at + 1:]
            if not quote.strip():
                continue
            self.write(entry("x", quote))
            self.assertEqual(self.check()[0], 0 if REQUEST.find(quote) >= 0 else 1, repr(quote))


class TestForms(Narrow):
    def test_inline_list_and_tables_read_the_same(self):
        rng = random.Random(3)
        self.make("narrowings = []")
        for _ in range(20):
            rows = [f"limit {rng.randrange(1000)}" for _ in range(rng.randrange(1, 5))]
            inline = "narrowings = [" + ", ".join(f"{{limit = '{r}'}}" for r in rows) + "]"
            tables = "".join(f"[[narrowings]]\nlimit = '''{r}'''\n" for r in rows)
            for form in (inline, tables):
                self.write(form)
                self.assertEqual(self.check()[0], 0, form)
                self.assertEqual(herd.assumptions(herd.load_task(self.root, "t1"), REQUEST), rows, form)


class TestSection(Narrow):
    def done(self, narrowings):
        self.make(narrowings, attacks=True)
        (self.root / "greet.txt").write_text("hello")
        herd.verify(self.root, "t1")
        p = run_herd(self.root, "done")
        self.assertEqual(p.returncode, 0, p.stderr)
        return (self.root / ".herd/tasks/t1/evidence.md").read_text(), herd.pr_body(self.root, "t1")

    def section(self, text):
        return text.split(HEADING + "\n\n", 1)[1].split("\n\n", 1)[0].splitlines()

    def test_every_entry_is_shown_with_its_quote_and_done_passes(self):
        md, body = self.done(entry("id an integer") + entry("one line each", "one line per product"))
        for text, after in ((md, "| id | status |"), (body, "**Result:**")):
            self.assertEqual(self.section(text), ["- id an integer", '- one line each (quote: "one line per product")'])
            self.assertLess(text.index(HEADING), text.index(after))

    def test_no_section_when_empty(self):
        md, body = self.done("narrowings = []")
        self.assertNotIn(HEADING, md + body)

    def test_a_bad_quote_is_never_shown_as_yours(self):
        md, body = self.done(entry("id an integer", "an integer id"))
        want = ['- id an integer (quote not in your request: "an integer id")']
        self.assertEqual(self.section(md), want)
        self.assertEqual(self.section(body), want)

    def test_generated_entries_are_all_counted(self):
        rng = random.Random(7)
        rows = [(rng.choice(["same limit", f"limit {i}", f"two\nlines {i}", f"## head {i}"]),
                 rng.choice([None, "id:short name", "(id:short name).\nPrint", "not there"])) for i in range(40)]
        task = {"narrowings": [{"limit": x} | ({} if q is None else {"quote": q}) for x, q in rows]}
        want = []
        for x, q in rows:
            line = " ".join(x.split())
            if q is not None:
                label = "quote" if REQUEST.find(q) >= 0 else "quote not in your request"
                line += f' ({label}: "{" ".join(q.split())}")'
            want.append(line)
        self.assertEqual(herd.assumptions(task, REQUEST), want)

    def test_a_wrongly_shaped_value_is_still_shown(self):
        self.assertEqual(herd.assumptions({"narrowings": ["id an integer"]}, REQUEST), ["id an integer"])
        self.assertEqual(herd.assumptions({"narrowings": "id an integer"}, REQUEST), ["id an integer"])
        self.assertEqual(herd.assumptions({}, REQUEST), [])

    def test_verify_warns_of_a_missing_key(self):
        self.make("", attacks=True)
        self.assertTrue(any("narrowings" in w for w in herd.verify(self.root, "t1")["warnings"]))


class TestBrief(unittest.TestCase):
    def test_designer_brief_and_criteria_skill_name_narrowings(self):
        self.assertIn("narrowings", herd.DESIGN_BRIEF)
        skill = (Path(SKILLS) / "criteria/SKILL.md").read_text()
        self.assertIn("narrowings = []", skill)
        self.assertIn("[[narrowings]]", skill)
        self.assertIn("narrowings", herd.TEMPLATE)


if __name__ == "__main__":
    unittest.main()
