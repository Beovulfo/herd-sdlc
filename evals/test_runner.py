"""The runner: --list, refusals of broken registries, replays into <results>/<version>/<eval>.replay.json."""
import contextlib
import io
import json
import random
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from evals import run

EVALS = Path(__file__).resolve().parent
ROOT = EVALS.parent
LIST_LINE = re.compile(r"^[a-z0-9_]+  (replay|scenario)  about [0-9]+\.[0-9]{2} USD \([0-9]+ runs\)  .+$")
EVAL_SRC = '''KIND = {kind}
DESCRIPTION = {desc}
RUNS = {runs}
COST_USD = {cost}


def score(run):
    return run.cost_usd > 0.05, "cost " + str(run.cost_usd)
'''


def head_version():
    """The Herd version of HEAD's plugin.json (HEAD is the only commit a shallow CI checkout is sure to have)."""
    raw = subprocess.run(["git", "-C", str(ROOT), "show", "HEAD:plugin/.claude-plugin/plugin.json"],
                         capture_output=True, check=True).stdout
    return json.loads(raw)["version"]


def write_run(root, n, version="0.19.3", cost=0.1, result=True):
    """A stored run in run_leg's layout: run-N.jsonl (with a result line), run-N/work and run-N/plugin."""
    root = Path(root)
    (root / f"run-{n}" / "work").mkdir(parents=True, exist_ok=True)
    (root / f"run-{n}" / "work" / "README.md").write_text("a generic work folder\n")
    if version is not None:
        manifest = root / f"run-{n}" / "plugin" / ".claude-plugin" / "plugin.json"
        manifest.parent.mkdir(parents=True, exist_ok=True)
        manifest.write_text(json.dumps({"name": "herd", "version": version}) + "\n")
    lines = [{"type": "system", "subtype": "init", "model": "claude-haiku-5-5"}]
    if result:
        lines.append({"type": "result", "subtype": "success", "total_cost_usd": cost})
    (root / f"run-{n}.jsonl").write_text("".join(json.dumps(x) + "\n" for x in lines))
    return root


def make_evals(base, specs):
    """An evals folder with one eval per spec: {name: (kind, description, runs, cost_usd)}, each with a fixture/."""
    base = Path(base)
    for name, (kind, desc, runs, cost) in specs.items():
        folder = base / name
        (folder / "fixture").mkdir(parents=True)
        (folder / "fixture" / "placeholder.txt").write_text("fixture\n")
        src = EVAL_SRC.format(kind=repr(kind), desc=repr(desc), runs=repr(runs), cost=repr(cost))
        (folder / "eval.py").write_text(src)
    return base


def invoke(argv, env=None):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = run.main(argv, env={"HOME": tempfile.gettempdir()} if env is None else env)
    return code, out.getvalue(), err.getvalue()


class TempCase(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="herd-eval-test-"))
        self.results = self.tmp / "results"

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def replay(self, path, *extra, ev="task_init"):
        return invoke(["--eval", ev, "--replay", str(path), "--results", str(self.results), *extra])


class TestList(unittest.TestCase):
    def test_the_real_folder_lists_its_evals(self):
        code, out, _ = invoke(["--list"])
        self.assertEqual(code, 0)
        lines = out.splitlines()
        names = [x.split()[0] for x in lines]
        self.assertEqual(names, sorted(names))
        self.assertEqual(set(names), {p.parent.name for p in EVALS.glob("*/eval.py")})
        for line in lines:
            self.assertRegex(line, LIST_LINE)
            self.assertRegex(line, r"^[a-z_]+  scenario  ")
            self.assertLessEqual(float(line.split("about ")[1].split()[0]), 1.0)

    def test_the_finish_eval_replays_its_recorded_runs(self):
        for case, passed in (("done", 1), ("stopped", 0)):
            with self.subTest(case=case), tempfile.TemporaryDirectory(prefix="herd-eval-list-") as out_dir:
                code, out, err = invoke(["--eval", "finish", "--replay", str(EVALS / "finish" / "recorded" / case),
                                         "--results", out_dir])
                self.assertEqual(code, 0, err)
                self.assertIn(f"finish: {passed}/1 passed", out)

    def test_the_na_use_eval_replays_its_recorded_runs(self):
        for case, passed in (("clean", 1), ("na_check", 0)):
            with self.subTest(case=case), tempfile.TemporaryDirectory(prefix="herd-eval-list-") as out_dir:
                code, out, err = invoke(["--eval", "na_use", "--replay", str(EVALS / "na_use" / "recorded" / case),
                                         "--results", out_dir])
                self.assertEqual(code, 0, err)
                self.assertIn(f"na_use: {passed}/1 passed", out)

    def test_seeded_random_registries_list_sorted_with_costs(self):
        rnd = random.Random(336)
        for _ in range(4):
            tmp = Path(tempfile.mkdtemp(prefix="herd-eval-reg-"))
            try:
                specs = {}
                for n in range(rnd.randint(2, 4)):
                    name = f"ev_{n}_{rnd.randint(0, 999)}"
                    specs[name] = (rnd.choice(["replay", "scenario"]), f"desc {n}", rnd.randint(1, 5),
                                   round(rnd.uniform(0, 2), 2))
                make_evals(tmp, specs)
                code, out, err = invoke(["--list", "--evals", str(tmp)])
                self.assertEqual(code, 0, err)
                want = [f"{name}  {k}  about {runs * c:.2f} USD ({runs} runs)  {d}"
                        for name, (k, d, runs, c) in sorted(specs.items())]
                self.assertEqual(out.splitlines(), want)
            finally:
                shutil.rmtree(tmp, ignore_errors=True)


class TestRegistryRefusals(TempCase):
    GOOD = ("scenario", "a good eval", 1, 0.3)

    def refused(self, mutate):
        base = make_evals(tempfile.mkdtemp(dir=self.tmp), {"good_one": self.GOOD})
        mutate(base / "good_one")
        code, out, err = invoke(["--list", "--evals", str(base)])
        self.assertEqual(code, 2, out)
        self.assertEqual(out, "")
        self.assertTrue(err.startswith("refused: "), err)
        self.assertEqual(err.count("\n"), 1)
        self.assertNotIn("Traceback", err)

    def rewrite(self, **source):
        """Writes eval.py from GOOD with some fields replaced by the given Python source text."""
        def mutate(folder):
            kind, desc, runs, cost = self.GOOD
            values = {"kind": repr(kind), "desc": repr(desc), "runs": repr(runs), "cost": repr(cost), **source}
            text = EVAL_SRC.format(**values)
            (folder / "eval.py").write_text(text)
        return mutate

    def test_each_wrong_field_is_refused(self):
        cases = [{"kind": "'live'"}, {"kind": "None"}, {"desc": "''"}, {"desc": "'   '"}, {"runs": "0"},
                 {"runs": "True"}, {"runs": "1.5"}, {"cost": "-1"}, {"cost": "float('inf')"}, {"cost": "True"},
                 {"cost": "'0.3'"}]
        for fields in cases:
            with self.subTest(fields=fields):
                self.refused(self.rewrite(**fields))

    def test_missing_field_and_missing_score_are_refused(self):
        def drop(name):
            def mutate(folder):
                text = (folder / "eval.py").read_text()
                (folder / "eval.py").write_text("\n".join(x for x in text.splitlines() if not x.startswith(name)))
            return mutate
        for name in ("KIND", "DESCRIPTION", "RUNS", "COST_USD"):
            with self.subTest(field=name):
                self.refused(drop(name))

        def no_score(folder):
            (folder / "eval.py").write_text('KIND = "replay"\nDESCRIPTION = "x"\nRUNS = 1\nCOST_USD = 0\nscore = 3\n')
        self.refused(no_score)

    def test_missing_fixture_bad_name_and_import_error_are_refused(self):
        def no_fixture(folder):
            shutil.rmtree(folder / "fixture")
        self.refused(no_fixture)

        base = make_evals(self.tmp / "evals", {"good_one": self.GOOD})
        shutil.copytree(base / "good_one", base / "Bad-Name")
        code, _, err = invoke(["--list", "--evals", str(base)])
        self.assertEqual(code, 2)
        self.assertIn("Bad-Name", err)
        shutil.rmtree(base / "Bad-Name")

        self.refused(lambda folder: (folder / "eval.py").write_text("import no_such_module_here\n"))

    def test_a_fixture_folder_without_eval_py_is_refused_and_empty_folders_are_ignored(self):
        base = make_evals(self.tmp / "evals", {"good_one": self.GOOD})
        (base / "orphan" / "fixture").mkdir(parents=True)
        code, _, err = invoke(["--list", "--evals", str(base)])
        self.assertEqual(code, 2)
        self.assertIn("no eval.py", err)
        shutil.rmtree(base / "orphan")
        (base / "results").mkdir()
        (base / "testdata").mkdir()
        self.assertEqual(invoke(["--list", "--evals", str(base)])[0], 0)


class TestReplay(TempCase):
    def test_a_root_replays_into_results_by_version(self):
        root = self.tmp / "root"
        write_run(root, 1)
        write_run(root, 2)
        code, out, err = self.replay(root)
        self.assertEqual(code, 0, err)
        path = self.results / "0.19.3" / "task_init.replay.json"
        self.assertIn(f"result: {path.resolve()}", out)  # the runner prints the real path (macOS: /private/var)
        data = json.loads(path.read_text())
        self.assertEqual((data["mode"], data["kind"], data["total"], data["herd_version"]), ("replay", "scenario", 2, "0.19.3"))
        self.assertIsNone(data["herd_ref"])
        self.assertEqual(data["model"], "claude-haiku-5-5")
        self.assertTrue(path.read_text().endswith("\n"))

    def test_one_log_replays_that_run_only(self):
        root = self.tmp / "root"
        write_run(root, 1)
        write_run(root, 2)
        code, _, err = self.replay(root / "run-2.jsonl")
        self.assertEqual(code, 0, err)
        self.assertEqual(json.loads((self.results / "0.19.3" / "task_init.replay.json").read_text())["total"], 1)

    def test_a_replay_eval_defaults_to_its_fixture(self):
        base = make_evals(self.tmp / "evals", {"stored": ("replay", "replays its fixture", 1, 0.0)})
        write_run(base / "stored" / "fixture", 1, cost=0.5)
        code, out, err = invoke(["--eval", "stored", "--replay", "--evals", str(base), "--results", str(self.results)])
        self.assertEqual(code, 0, err)
        data = json.loads((self.results / "0.19.3" / "stored.replay.json").read_text())
        self.assertEqual((data["passed"], data["kind"]), (1, "replay"))
        code, _, err = invoke(["--eval", "stored", "--evals", str(base), "--results", str(self.results), "--overwrite"])
        self.assertEqual(code, 0, err)  # no --replay at all: a replay eval still replays its fixture/
        code, _, err = invoke(["--eval", "task_init", "--replay", "--results", str(self.results)])
        self.assertEqual(code, 2)
        self.assertIn("needs a PATH", err)

    def test_the_tag_and_its_commit_both_resolve(self):
        version = head_version()
        root = self.tmp / "root"
        write_run(root, 1, version=version)
        sha = subprocess.run(["git", "-C", str(ROOT), "rev-parse", "--verify", "HEAD^{commit}"], capture_output=True,
                             text=True, check=True).stdout.strip()
        for ref in ("HEAD", sha):
            with self.subTest(ref=ref):
                code, _, err = self.replay(root, "--herd-tag", ref, "--overwrite")
                self.assertEqual(code, 0, err)
                data = json.loads((self.results / version / "task_init.replay.json").read_text())
                self.assertEqual((data["herd_ref"], data["herd_version"]), (sha, version))

    def test_a_tag_that_names_another_version_is_refused(self):
        root = self.tmp / "root"
        write_run(root, 1, version="0.0.1")
        code, _, err = self.replay(root, "--herd-tag", "HEAD")
        self.assertEqual(code, 2)
        self.assertIn("0.0.1", err)
        self.assertFalse((self.results / "0.0.1").exists())

    def test_seeded_random_roots_replay_with_their_own_counts(self):
        rnd = random.Random(7)
        for _ in range(4):
            root = self.tmp / f"root{rnd.randint(0, 10**6)}"
            costs = [round(rnd.uniform(0, 1), 2) for _ in range(rnd.randint(1, 4))]
            for n, cost in enumerate(costs, 1):
                write_run(root, n, cost=cost)
            code, _, err = self.replay(root, "--overwrite")
            self.assertEqual(code, 0, err)
            data = json.loads((self.results / "0.19.3" / "task_init.replay.json").read_text())
            self.assertEqual(data["total"], len(costs))
            self.assertAlmostEqual(data["cost_usd"], sum(costs))
            self.assertEqual(data["passed"], 0)  # stored runs of this shape hold no herd init call


class TestNoSharedNames(unittest.TestCase):
    """Adding an eval folder edits no shared file: no fixed list of eval names here or in the README."""

    def folders(self):
        return sorted(d.name for d in EVALS.iterdir() if (d / "eval.py").is_file())

    def test_list_names_equal_the_folders_holding_eval_py(self):
        code, out, err = invoke(["--list"])
        self.assertEqual(code, 0, err)
        self.assertEqual([x.split()[0] for x in out.splitlines()], self.folders())

    def test_this_file_has_no_list_of_two_eval_names(self):
        names = "|".join(re.escape(n) for n in self.folders())
        pair = re.compile(rf'"({names})"\s*,\s*"({names})"')
        lines = Path(__file__).read_text().split("class TestNoSharedNames")[0].splitlines()
        self.assertEqual([x for x in lines if pair.search(x)], [], "a fixed list of eval names: derive it from the folders")

    def test_the_readme_has_no_per_eval_heading(self):
        headings = [x for x in (EVALS / "README.md").read_text().splitlines() if x.startswith("#")]
        hits = [h for h in headings for n in self.folders() if re.search(rf"(?<![a-z0-9_]){n}(?![a-z0-9_])", h)]
        self.assertEqual(hits, [], "per-eval sections belong in evals/<name>/README.md")


if __name__ == "__main__":
    unittest.main()
