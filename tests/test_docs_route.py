"""Issue #227: the docs route. `herd init --docs "<check>"` starts a task with no design step and no attacks; red
first stays; the changed paths decide by code that only documentation changed, and `herd reopen --standard` is the way
out when code must change."""
import json
import os
import unittest
from unittest import mock

from scripts import herd
from tests.test_harness_rules import Base, git

CHECK = "grep -q 'costs 2 USD' README.md"
REQUEST = "README says it costs 3 USD; it costs 2 USD. Fix the README."


class DocsBase(Base):
    refuses_first = True  # the first-verify attack refusal is live: the docs route must not need it

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        root = herd.Path(cls.template.name)
        (root / "README.md").write_text("# App\n\nIt costs 3 USD.\n")
        (root / "app.py").write_text("def f():\n    return 0\n")
        git(cls.template.name, "add", "-A")
        git(cls.template.name, "commit", "-q", "-m", "app")

    def docs(self, check=CHECK):
        herd.init_task(self.root, "t1", "Fix the price in the README", docs_check=check, request=REQUEST)

    def fix_readme(self):
        (self.root / "README.md").write_text("# App\n\nIt costs 2 USD.\n")

    def docs_problems(self):
        return [p for p in herd.problems(self.root, "t1") if p.startswith("docs route")]


class DocsInit(DocsBase):
    def test_init_writes_a_docs_task_and_keeps_the_route_in_start_json(self):
        self.docs()
        task = herd.load_task(self.root, "t1")
        self.assertEqual(task["route"], "docs")
        self.assertEqual([(c["id"], c["check"]) for c in task["criteria"]], [("C1", CHECK)])
        self.assertEqual(herd.validate_task(task), [])
        self.assertEqual(json.loads((self.root / ".herd/tasks/t1/start.json").read_text())["route"], "docs")

    def test_editing_task_toml_cannot_leave_the_docs_route(self):
        self.docs()
        path = self.root / ".herd/tasks/t1/task.toml"
        path.write_text(path.read_text().replace('route = "docs"', 'route = "quick"'))
        self.assertEqual(herd.load_task(self.root, "t1")["route"], "docs")

    def test_status_says_there_is_no_design_step(self):
        self.docs()
        lines = herd.routing(self.root, "t1")
        self.assertIn("Design: none (docs route: no design step and no attacks)", lines)
        self.assertTrue(any(x.startswith("Build: ") for x in lines), lines)

    def test_refusals_before_anything_is_written(self):
        for kwargs in ({"docs_check": " "}, {"docs_check": CHECK, "quick_check": CHECK},
                       {"docs_check": CHECK, "fix_check": CHECK}, {"docs_check": CHECK, "route": "standard"}):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                herd.init_task(self.root, "t1", "Fix the README", **kwargs)
        with self.assertRaises(ValueError):  # a high risk floor (herd.toml) is refused, from the request too
            herd.init_task(self.root, "t1", "Fix the docs", docs_check=CHECK, request="Document herd.toml")
        self.assertFalse((self.root / ".herd/tasks/t1").exists())

    def test_cli_option(self):
        p = self.cli("init", "t1", "Fix the price in the README", "--docs", CHECK, "--request", REQUEST)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("route: docs (--docs)", p.stdout)
        self.assertIn("created docs task t1", p.stdout)
        self.assertEqual(herd.load_task(self.root, "t1")["route"], "docs")
        p = self.cli("init", "t2", "Fix it", "--docs")
        self.assertEqual(p.returncode, 1)
        self.assertNotIn("Traceback", p.stderr)

    def test_a_docs_task_needs_a_runnable_check_and_may_have_more_criteria(self):
        task = {"route": "docs", "goal": "g", "criteria": [{"id": "C1", "text": "t", "source": "agent-proposed",
                                                            "check": ""}]}
        self.assertIn("docs route needs a criterion with a runnable check", herd.validate_task(task))
        task["criteria"].append({"id": "C2", "text": "t2", "source": "human", "check": CHECK})
        self.assertEqual(herd.validate_task(task), [])


class DocsFlow(DocsBase):
    def test_no_design_no_attacks_and_red_first_still_runs(self):
        self.docs()
        ev = herd.verify(self.root, "t1")  # no attack note, no ANSWERS.md: the first verify is not refused
        self.assertEqual(ev["red"]["failed"], 1)
        self.fix_readme()
        ev = herd.verify(self.root, "t1")
        self.assertEqual(ev["summary"]["passing"], 1)
        self.assertEqual(herd.problems(self.root, "t1"), [])
        report = herd.report(ev, herd.load_notes(self.root, "t1"))
        self.assertIn("Route: docs", report)
        self.assertNotIn("Adversarial pass", report)

    def test_a_check_that_passes_before_the_work_is_still_red_first_refused(self):
        self.docs("grep -q App README.md")
        herd.verify(self.root, "t1")
        self.fix_readme()
        herd.verify(self.root, "t1")
        self.assertIn("no check failed at the first verify", " ".join(self.docs_problems()))


class DocsPaths(DocsBase):
    def verified(self):
        self.docs()
        herd.verify(self.root, "t1")
        self.fix_readme()

    def test_a_code_change_is_refused_with_the_way_out_and_warned_at_verify(self):
        self.verified()
        (self.root / "app.py").write_text("def f():\n    return 1\n")
        ev = herd.verify(self.root, "t1")
        text = " ".join(self.docs_problems())
        self.assertIn("not docs files: app.py", text)
        self.assertIn("herd reopen --standard t1", text)
        self.assertTrue(any(w.startswith("docs route") for w in ev["warnings"]), ev["warnings"])

    def test_a_deleted_code_file_counts(self):
        self.verified()
        (self.root / "app.py").unlink()
        herd.verify(self.root, "t1")
        self.assertIn("app.py", " ".join(self.docs_problems()))

    def test_docs_and_images_pass_and_behaviour_files_do_not(self):
        self.verified()
        (self.root / "docs").mkdir()
        (self.root / "docs/guide.md").write_text("guide\n")
        (self.root / "docs/shot.png").write_bytes(b"\x89PNG")
        herd.verify(self.root, "t1")
        self.assertEqual(self.docs_problems(), [])
        for path in (".github/PULL_REQUEST_TEMPLATE.md", "skills/run/SKILL.md", "CLAUDE.md", "AGENTS.md", "notes.txt",
                     "Makefile"):
            with self.subTest(path=path):
                (self.root / path).parent.mkdir(parents=True, exist_ok=True)
                (self.root / path).write_text("x\n")
                herd.verify(self.root, "t1")
                self.assertIn(path, " ".join(self.docs_problems()))
                (self.root / path).unlink()

    def test_herd_toml_docs_code_names_prose_that_is_behaviour(self):
        self.assertFalse(herd.is_docs_file("plugin/skills/run/quick.md", ["plugin/skills/**"]))
        self.assertTrue(herd.is_docs_file("docs/quick.md", ["plugin/skills/**"]))
        self.verified()
        (self.root / "prompts").mkdir()
        (self.root / "prompts/system.md").write_text("You are...\n")
        with mock.patch.object(herd, "_docs_code_globs", return_value=["prompts/**"]):
            herd.verify(self.root, "t1")
        self.assertIn("prompts/system.md", " ".join(self.docs_problems()))

    def test_unknown_changes_or_config_fail_closed(self):
        self.verified()
        with mock.patch.object(herd, "task_changes", return_value=None):
            herd.verify(self.root, "t1")
        self.assertIn("cannot be told", " ".join(self.docs_problems()))
        self.assertEqual(herd.docs_faults(self.root, {"head": "x"}, []), ["(unknown)"])
        (self.root / "herd.toml").write_text('[docs]\ncode = "not a list"\n')
        self.assertIsNone(herd._docs_code_globs(self.root))

    def test_the_benchmark_switch_turns_the_group_off(self):
        self.verified()
        (self.root / "app.py").write_text("x = 1\n")
        herd.verify(self.root, "t1")
        self.assertTrue(self.docs_problems())
        with mock.patch.dict(os.environ, {"HERD_BENCH_RUN": "1", "HERD_BENCH_RULES_OFF": "docs-route"}):
            self.assertEqual(self.docs_problems(), [])


class DocsToStandard(DocsBase):
    def test_reopen_standard_turns_a_docs_task_into_a_standard_one(self):
        self.docs()
        herd.verify(self.root, "t1")
        herd.reopen_task(self.root, "t1", standard=True)
        task = herd.load_task(self.root, "t1")
        self.assertEqual(task["route"], "standard")
        self.assertNotIn("route", json.loads((self.root / ".herd/tasks/t1/start.json").read_text()))
        notes = herd.load_notes(self.root, "t1")
        self.assertIn("turned the docs task into a standard task", notes[-1]["text"])
        (self.root / "app.py").write_text("x = 1\n")
        herd.verify(self.root, "t1")
        self.assertEqual(self.docs_problems(), [])  # the path rule is gone; the standard rules apply
        self.assertTrue(any("attack" in p or "design" in p.lower() or "ANSWERS" in p
                            for p in herd.problems(self.root, "t1")))

    def test_a_quick_task_is_not_converted(self):
        herd.init_task(self.root, "t1", "Fix the README", quick_check=CHECK)
        with self.assertRaises(ValueError):
            herd.reopen_task(self.root, "t1", standard=True)


class DocsGroup(unittest.TestCase):
    def test_the_rule_has_its_own_group(self):
        self.assertIn("docs-route", herd.RULE_GROUPS)
        self.assertEqual([r for r, g, _ in herd.RULES if g == "docs-route"], ["docs-not-prose", "docs-red-failed"])


if __name__ == "__main__":
    unittest.main()
