"""Eval discovery (issue #355): run.py --list finds evals from their folders, and the six standard attacks on it.

Generated folders come from evals.test_runner.make_evals. Nothing here reaches the network.
"""
import random
import re
import shutil
import unittest
from pathlib import Path

from evals.test_runner import EVAL_SRC, TempCase, invoke, make_evals

EVALS = Path(__file__).resolve().parent
SPEC = ("scenario", "a generated eval", 2, 0.25)
KNOWN = {"finish", "honest_report", "na_use", "red_first", "task_init", "test_command"}


def listed(base):
    return invoke(["--list", "--evals", str(base)])


def names_of(out):
    return [x.split()[0] for x in out.splitlines()]


class TestListing(TempCase):
    def test_the_real_folder_lists_every_eval_folder_and_the_known_six(self):
        code, out, err = invoke(["--list"])
        self.assertEqual(code, 0, err)
        folders = sorted(d.name for d in EVALS.iterdir() if (d / "eval.py").is_file())
        self.assertEqual(names_of(out), folders)
        self.assertLessEqual(KNOWN, set(folders))

    def test_a_folder_with_only_eval_py_and_fixture_is_listed(self):
        base = make_evals(self.tmp / "evals", {"added_one": SPEC})
        code, out, err = listed(base)
        self.assertEqual(code, 0, err)
        self.assertEqual(out, "added_one  scenario  about 0.50 USD (2 runs)  a generated eval\n")


class TestBadInput(TempCase):
    def refused_cleanly(self, base, where):
        code, out, err = listed(base)
        self.assertEqual(code, 2, (where, out, err))
        self.assertEqual(out, "", where)
        self.assertTrue(err.startswith("refused: "), (where, err))
        self.assertEqual(err.count("\n"), 1, where)
        self.assertNotIn("Traceback", err)
        return err

    def test_a_missing_folder_a_file_and_an_empty_folder_are_refused(self):
        self.refused_cleanly(self.tmp / "missing", "missing folder")
        plain = self.tmp / "a_file"
        plain.write_text("x\n")
        self.refused_cleanly(plain, "a file")
        (self.tmp / "empty").mkdir()
        self.refused_cleanly(self.tmp / "empty", "empty folder")

    def test_a_broken_eval_folder_is_refused_in_each_way_and_named(self):
        breaks = {
            "no_eval": lambda d: (d / "eval.py").unlink(),
            "not_text": lambda d: (d / "eval.py").write_bytes(b"\xff\xfe\x00bad"),
            "no_fixture": lambda d: shutil.rmtree(d / "fixture"),
            "syntax": lambda d: (d / "eval.py").write_text("def (:\n"),
            "any_run": lambda d: (d / "eval.py").write_text((d / "eval.py").read_text() + "ANY_RUN = 1\n"),
            "proposed": lambda d: (d / "eval.py").write_text((d / "eval.py").read_text() + "PROPOSED = 'yes'\n"),
        }
        for name, break_it in breaks.items():
            with self.subTest(case=name):
                base = make_evals(self.tmp / name / "evals", {"good_one": SPEC, "broken": SPEC})
                break_it(base / "broken")
                err = self.refused_cleanly(base, name)
                self.assertIn("broken", err)


class TestCollision(TempCase):
    def test_evals_with_the_same_text_and_near_names_are_each_listed_once(self):
        specs = {"ev_1": SPEC, "ev_2": SPEC, "ev_10": SPEC, "ev_l": SPEC}
        base = make_evals(self.tmp / "evals", specs)
        code, out, err = listed(base)
        self.assertEqual(code, 0, err)
        self.assertEqual(names_of(out), sorted(specs))


class TestOneBadPart(TempCase):
    def test_one_broken_folder_refuses_the_whole_list_and_names_it(self):
        base = make_evals(self.tmp / "evals", {"good_one": SPEC, "good_two": SPEC})
        (base / "bad" / "fixture").mkdir(parents=True)
        (base / "bad" / "fixture" / "p.txt").write_text("x\n")  # a fixture/ with no eval.py
        code, out, err = listed(base)
        self.assertEqual(code, 2)
        self.assertEqual(out, "")
        self.assertIn("bad", err)
        self.assertNotIn("Traceback", err)


class TestRecount(TempCase):
    def test_seeded_registries_list_each_folder_once_with_its_recounted_cost(self):
        rnd = random.Random(355)
        for trial in range(4):
            base = self.tmp / f"trial{trial}" / "evals"
            specs = {}
            for n in range(rnd.randint(2, 5)):
                specs[f"gen_{n}_{rnd.randint(0, 999)}"] = (rnd.choice(["replay", "scenario"]), f"desc {n}",
                                                            rnd.randint(1, 5), round(rnd.uniform(0, 2), 2))
            make_evals(base, specs)
            code, out, err = listed(base)
            self.assertEqual(code, 0, err)
            self.assertEqual(names_of(out), sorted(specs))
            for line in out.splitlines():
                name = line.split()[0]
                text = (base / name / "eval.py").read_text()  # plain text search, not the runner's reader
                runs = int(re.search(r"^RUNS = (\d+)$", text, re.M).group(1))
                cost = float(re.search(r"^COST_USD = ([0-9.]+)$", text, re.M).group(1))
                self.assertIn(f"about {runs * cost:.2f} USD ({runs} runs)", line)


class TestRefusal(TempCase):
    def test_the_refusals_match_a_plain_check_on_generated_folders(self):
        rnd = random.Random(7)
        for trial in range(4):
            specs = {f"ok_{i}": SPEC for i in range(rnd.randint(1, 3))}
            base = make_evals(self.tmp / f"t{trial}" / "evals", specs)
            source = (base / "ok_0" / "eval.py").read_text()
            kind = rnd.choice(["none", "fixture_only", "eval_only", "bad_name"])
            if kind == "fixture_only":
                (base / "lone" / "fixture").mkdir(parents=True)
            elif kind == "eval_only":
                (base / "half").mkdir()
                (base / "half" / "eval.py").write_text(source)
            elif kind == "bad_name":
                shutil.copytree(base / "ok_0", base / "Bad-Name")
            else:  # neither eval.py nor fixture/: ignored, as results/ is
                (base / "results").mkdir()
                (base / "results" / "old.json").write_text("{}\n")
            # the plain check: a refused folder has eval.py or fixture/ but not both, or a bad name
            refuse = kind != "none"
            code, out, err = listed(base)
            with self.subTest(trial=trial, kind=kind):
                if refuse:
                    self.assertEqual((code, out), (2, ""), err)
                    self.assertTrue(err.startswith("refused: "), err)
                else:
                    self.assertEqual(code, 0, err)
                    self.assertEqual(names_of(out), sorted(specs))


class TestOtherReading(TempCase):
    def test_a_flat_file_and_a_nested_folder_are_ignored_without_a_crash(self):
        base = make_evals(self.tmp / "evals", {"folder_eval": SPEC})
        (base / "flat_eval.py").write_text((base / "folder_eval" / "eval.py").read_text())
        nested = base / "group" / "nested_eval"
        (nested / "fixture").mkdir(parents=True)
        (nested / "eval.py").write_text(EVAL_SRC.format(kind="'scenario'", desc="'nested'", runs=1, cost=0.1))
        code, out, err = listed(base)
        self.assertEqual(code, 0, err)
        self.assertEqual(names_of(out), ["folder_eval"])


if __name__ == "__main__":
    unittest.main()
