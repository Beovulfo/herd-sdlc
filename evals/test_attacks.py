"""Adversarial checks of the eval runner (issue #336): bad input, collisions, one bad part, recounts and refusals.

Each class is one attack named in the task's notes. Recount and Refusal use separate, simpler code to find the
answer, so a bug in run.py cannot agree with its own check.
"""
import json
import os
import random
import re
import shutil
import tempfile
import unittest
from pathlib import Path

from evals.test_runner import EVAL_SRC, invoke, make_evals, write_run

RECOUNT_EVAL = '''KIND = "replay"
DESCRIPTION = "cost at least half a dollar"
RUNS = 1
COST_USD = 0


def score(run):
    return run.cost_usd >= 0.5, "cost " + str(run.cost_usd)
'''
MANIFEST = ("run-1", "plugin", ".claude-plugin", "plugin.json")


def _log_line(root, text):
    (root / "run-1.jsonl").write_text((root / "run-1.jsonl").read_text() + text + "\n")


def _manifest(root, text):
    (root.joinpath(*MANIFEST)).write_text(text)


def _no_work(root):
    shutil.rmtree(root / "run-1" / "work")


def _no_result(root):
    (root / "run-1.jsonl").write_text('{"type": "system"}\n')


def _not_utf8(root):
    (root / "run-1.jsonl").write_bytes(b"\xff\xfe\x00 not text\n")


# each stored-run fault a replay must refuse, by name
STORED_FAULTS = {
    "no_work": _no_work,
    "bad_json": lambda root: _log_line(root, "{not json"),
    "not_object": lambda root: _log_line(root, "[1, 2]"),
    "no_result": _no_result,
    "not_utf8": _not_utf8,
    "bad_plugin": lambda root: _manifest(root, "{"),
    "dotdot_version": lambda root: _manifest(root, '{"version": "1..2"}'),
    "bad_chars_version": lambda root: _manifest(root, '{"version": "a b"}'),
    "int_version": lambda root: _manifest(root, '{"version": 5}'),
}


class Attack(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="herd-eval-attack-"))
        self.results = self.tmp / "results"

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def replay(self, path, *extra, evals=None):
        argv = ["--eval", "task_init", "--replay", str(path), "--results", str(self.results), *extra]
        if evals is not None:
            argv += ["--evals", str(evals)]
        return invoke(argv)

    def written(self):
        return sorted(self.results.rglob("*.json")) if self.results.exists() else []

    def refused_cleanly(self, code, err):
        self.assertEqual(code, 2, err)
        self.assertTrue(err.startswith("refused: "), err)
        self.assertNotIn("Traceback", err)
        self.assertEqual(self.written(), [])


class BadInput(Attack):
    def test_bad_flags_are_argparse_errors_or_refusals(self):
        cases = [["--max-usd", "nan"], ["--max-usd", "-1"], ["--max-usd", "x"], ["--timeout", "0"],
                 ["--runs", "many"], ["--no-such-flag"], ["--eval"],
                 ["--eval", "task_init", "--herd-tag", "HEAD", "--runs", "0", "--results", "unused"]]
        for argv in cases:
            with self.subTest(argv=argv):
                code, _, err = invoke(argv)
                self.assertEqual(code, 2, err)
                self.assertNotIn("Traceback", err)
                self.assertTrue(err.strip(), "a bad flag must say why")

    def test_bad_eval_folders_are_refused(self):
        bodies = ["KIND = \n", "KIND = 'replay'\n", "KIND = 'replay'\nDESCRIPTION = 'x'\nRUNS = 1\nCOST_USD = 0\nscore = 3\n",
                  "import no_such_module_336\n"]
        for n, body in enumerate(bodies):
            with self.subTest(body=body[:20]):
                base = make_evals(self.tmp / f"evals{n}", {"bad": ("replay", "x", 1, 0.0)})
                (base / "bad" / "eval.py").write_text(body)
                code, out, err = invoke(["--list", "--evals", str(base)])
                self.refused_cleanly(code, err)
                self.assertEqual(out, "")

    def test_bad_fixture_prompts_are_refused_before_anything_starts(self):
        variants = {"missing": None, "empty": b"  \n", "not_utf8": b"\xff\xfe\x00"}
        for name, data in variants.items():
            with self.subTest(prompt=name):
                base = make_evals(self.tmp / f"evals-{name}", {"prompted": ("scenario", "p", 1, 0.1)})
                if data is not None:
                    (base / "prompted" / "fixture" / "prompt.md").write_bytes(data)
                code, _, err = invoke(["--eval", "prompted", "--herd-tag", "HEAD", "--evals", str(base),
                                       "--results", str(self.results), "--root", str(self.tmp / "runs")])
                self.refused_cleanly(code, err)
                self.assertFalse((self.tmp / "runs").exists())

    def test_bad_stored_runs_are_refused(self):
        for name, mutate in STORED_FAULTS.items():
            with self.subTest(fault=name):
                root = self.tmp / name
                write_run(root, 1)
                mutate(root)
                code, _, err = self.replay(root)
                self.refused_cleanly(code, err)


class Collision(Attack):
    def test_run_1_and_run_01_both_count_as_refused(self):
        root = self.tmp / "root"
        write_run(root, 1)
        write_run(root, "01")
        code, _, err = self.replay(root)
        self.refused_cleanly(code, err)

    def test_mixed_versions_are_refused(self):
        root = self.tmp / "root"
        write_run(root, 1, version="0.19.2")
        write_run(root, 2, version="0.19.3")
        code, _, err = self.replay(root)
        self.assertEqual(code, 2)
        self.assertIn("different Herd versions", err)
        self.assertEqual(self.written(), [])

    def test_a_tag_that_contradicts_the_runs_is_refused(self):
        root = self.tmp / "root"
        write_run(root, 1, version="0.0.1")
        code, _, err = self.replay(root, "--herd-tag", "HEAD")
        self.assertEqual(code, 2)
        self.assertIn("0.0.1", err)
        self.assertEqual(self.written(), [])

    def test_identical_looking_runs_are_each_counted(self):
        root = self.tmp / "root"
        write_run(root, 1)
        write_run(root, 2)
        code, _, err = self.replay(root)
        self.assertEqual(code, 0, err)
        data = json.loads((self.results / "0.19.3" / "task_init.replay.json").read_text())
        self.assertEqual([r["run"] for r in data["runs"]], [1, 2])

    def test_a_replay_never_overwrites_a_live_result(self):
        root = self.tmp / "root"
        write_run(root, 1)
        live = self.results / "0.19.3" / "task_init.json"
        live.parent.mkdir(parents=True)
        live.write_text("LIVE RESULT\n")
        code, _, err = self.replay(root)
        self.assertEqual(code, 0, err)
        self.assertEqual(live.read_text(), "LIVE RESULT\n")
        self.assertTrue((self.results / "0.19.3" / "task_init.replay.json").is_file())


class OneBadPart(Attack):
    def test_a_half_run_fails_the_whole_replay(self):
        root = self.tmp / "root"
        write_run(root, 1)
        write_run(root, 2)
        (root / "run-2.jsonl").unlink()
        code, _, err = self.replay(root)
        self.refused_cleanly(code, err)

    def test_one_bad_log_among_good_ones_refuses_the_replay(self):
        root = self.tmp / "root"
        write_run(root, 1)
        write_run(root, 2)
        (root / "run-2.jsonl").write_text('{"type": "result"}\nnot json\n')
        code, _, err = self.replay(root)
        self.refused_cleanly(code, err)

    def test_a_broken_eval_folder_refuses_even_when_another_is_asked_for(self):
        base = make_evals(self.tmp / "evals", {"good_one": ("scenario", "ok", 1, 0.1), "bad_one": ("scenario", "x", 1, 0.1)})
        (base / "bad_one" / "eval.py").write_text(EVAL_SRC.format(kind="'live'", desc="'x'", runs=1, cost=0.1))
        code, out, err = invoke(["--list", "--evals", str(base)])
        self.assertEqual(code, 2, err)
        self.assertEqual(out, "", "a partial list is not a refusal and must not print")
        code, _, err = invoke(["--eval", "good_one", "--replay", str(self.tmp), "--evals", str(base)])
        self.assertEqual(code, 2, err)

    def test_a_warning_is_not_a_pass(self):
        root = self.tmp / "root"
        write_run(root, 1)
        write_run(root, 2, version=None)
        code, _, err = self.replay(root)
        self.assertEqual(code, 2, err)
        self.assertEqual(self.written(), [])


def _run_fault(root, num):
    """The version of run num (None without a plugin.json), or the string 'fault' when the run is unusable."""
    log, folder = root / f"run-{num}.jsonl", root / f"run-{num}"
    if not (log.is_file() and (folder / "work").is_dir()):
        return "fault"
    try:
        events = [json.loads(x) for x in log.read_text().splitlines() if x.strip()]
    except ValueError:
        return "fault"
    if not all(isinstance(e, dict) for e in events) or not any(e.get("type") == "result" for e in events):
        return "fault"
    manifest = folder / "plugin" / ".claude-plugin" / "plugin.json"
    if not manifest.exists():
        return None
    try:
        version = json.loads(manifest.read_text()).get("version")
    except (ValueError, AttributeError):
        return "fault"
    return version if isinstance(version, str) else "fault"


def disk_fault(root):
    """Separate, plain check of a run_leg root on disk: True when the replay must be refused."""
    numbers = {}
    for entry in root.iterdir():
        m = re.fullmatch(r"run-([0-9]+)(\.jsonl)?", entry.name)
        if m:
            numbers.setdefault(int(m.group(1)), set()).add(m.group(1))
    if any(len(spellings) > 1 for spellings in numbers.values()):
        return True
    versions = {_run_fault(root, num) for num in numbers}
    return len(versions) != 1 or None in versions or "fault" in versions


class HostileRuns(Attack):
    """Found by a fresh review: what a run leaves behind never raises, hangs or is read from outside the run."""

    def run_with_init(self, command="python3 /p/herd.py init", task='goal = "g"\n'):
        root = self.tmp / f"root{len(list(self.tmp.iterdir()))}"
        write_run(root, 1)
        call = {"type": "assistant", "message": {"content": [{"type": "tool_use", "id": "t", "name": "Bash",
                                                              "input": {"command": command}}]}}
        done = {"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": "t", "content": "ok"}]}}
        end = {"type": "result", "subtype": "success", "total_cost_usd": 10 ** 400}
        (root / "run-1.jsonl").write_text("".join(json.dumps(e) + "\n" for e in (call, done, end)))
        folder = root / "run-1" / "work" / ".herd" / "tasks" / "h"
        shutil.rmtree(folder.parent, ignore_errors=True)
        folder.mkdir(parents=True)
        (folder / "task.toml").write_text(task)
        return root, folder

    def verdict(self, root):
        from evals.registry import load_evals
        from evals.runs import Run
        from evals.test_runner import ROOT
        return load_evals(ROOT / "evals")["task_init"].score(Run(root / "run-1.jsonl", root / "run-1" / "work"))[0]

    def test_real_init_calls_pass_and_look_alikes_fail(self):
        for command in ("python3 /p/herd.py init; echo done", "python3 -B /p/herd.py init",
                        "cd x &&\npython3 '/a b/herd.py' init s", "X=1 python3 /p/herd.py init",
                        "# don't skip\npython3 /p/herd.py init # start"):
            with self.subTest(command=command):
                self.assertTrue(self.verdict(self.run_with_init(command)[0]))
        for command in ("echo python3 /p/herd.py init", "python3 /p/herd.py init --help",
                        "python3 /p/herd.py status # init"):
            with self.subTest(command=command):
                self.assertFalse(self.verdict(self.run_with_init(command)[0]))
        self.assertFalse(self.verdict(self.run_with_init(task="")[0]))

    def test_links_and_fifos_are_not_run_state(self):
        outside = self.tmp / "outside.toml"
        outside.write_text('goal = "outside"\n')
        for make in (lambda p: p.symlink_to(outside), os.mkfifo):
            root, folder = self.run_with_init()
            (folder / "task.toml").unlink()
            make(folder / "task.toml")
            self.assertFalse(self.verdict(root))

    def test_a_huge_cost_and_deep_json_do_not_raise(self):
        root, _ = self.run_with_init()
        code, _, err = self.replay(root)
        self.assertEqual(code, 0, err)
        (root / "run-1.jsonl").write_text("[" * 100000 + "\n")
        code, _, err = self.replay(root, "--overwrite")
        self.assertEqual(code, 2, err)
        self.assertNotIn("Traceback", err)

    def test_a_result_that_appears_meanwhile_is_kept(self):
        from evals.run import write_result
        slot = self.tmp / "r" / "task_init.json"
        first = write_result(slot, "first\n", False)
        second = write_result(slot, "second\n", False)
        self.assertEqual((first.read_text(), second.read_text()), ("first\n", "second\n"))
        self.assertNotEqual(first, second)

    def test_replay_dry_run_and_nul_prompt_are_refused(self):
        root, _ = self.run_with_init()
        self.refused_cleanly(*self.replay(root, "--dry-run")[::2])
        base = make_evals(self.tmp / "evals", {"nul": ("scenario", "n", 1, 0.1)})
        (base / "nul" / "fixture" / "prompt.md").write_bytes(b"a\0b")
        code, _, err = invoke(["--eval", "nul", "--herd-tag", "HEAD", "--evals", str(base),
                               "--results", str(self.results), "--root", str(self.tmp / "runs")])
        self.refused_cleanly(code, err)
        self.assertFalse((self.tmp / "runs").exists())


class Recount(Attack):
    def test_the_totals_match_a_recount_from_the_logs(self):
        rnd = random.Random(336)
        base = make_evals(self.tmp / "evals", {"stored": ("replay", "half a dollar", 1, 0.0)})
        (base / "stored" / "eval.py").write_text(RECOUNT_EVAL)
        for case in range(5):
            root = self.tmp / f"root{case}"
            costs = [round(rnd.choice([0.0, 0.2, 0.5, 0.75, rnd.uniform(0, 1)]), 3) for _ in range(rnd.randint(1, 4))]
            for n, cost in enumerate(costs, 1):
                write_run(root, n, cost=cost)
            code, _, err = invoke(["--eval", "stored", "--replay", str(root), "--results", str(self.results),
                                   "--evals", str(base), "--overwrite"])
            self.assertEqual(code, 0, err)
            data = json.loads((self.results / "0.19.3" / "stored.replay.json").read_text())
            # the recount: read each log's result line directly, no runner code
            recount = []
            for n in range(1, len(costs) + 1):
                result = [json.loads(x) for x in (root / f"run-{n}.jsonl").read_text().splitlines()
                          if '"type": "result"' in x][-1]
                recount.append(result["total_cost_usd"] >= 0.5)
            self.assertEqual(data["total"], len(costs))
            self.assertEqual(data["passed"], sum(recount))
            self.assertAlmostEqual(data["pass_rate"], sum(recount) / len(costs))
            self.assertAlmostEqual(data["cost_usd"], sum(costs), places=9)
            self.assertEqual([r["passed"] for r in data["runs"]], recount)


class Refusal(Attack):
    def test_refused_exactly_when_the_disk_has_a_fault(self):
        rnd = random.Random(1336)
        kinds = ["ok", "no_work", "no_log", "bad_line", "no_result", "bad_plugin", "other_version", "dup_spelling"]
        for case in range(25):
            root = self.tmp / f"case{case}"
            count = rnd.randint(1, 3)
            for n in range(1, count + 1):
                kind = rnd.choice(kinds)
                write_run(root, n, version="0.0.1" if kind == "other_version" else "0.19.3")
                log, folder = root / f"run-{n}.jsonl", root / f"run-{n}"
                if kind == "no_work":
                    shutil.rmtree(folder / "work")
                elif kind == "no_log":
                    log.unlink()
                elif kind == "bad_line":
                    log.write_text(log.read_text() + "oops\n")
                elif kind == "no_result":
                    log.write_text('{"type": "system"}\n')
                elif kind == "bad_plugin":
                    (folder / "plugin" / ".claude-plugin" / "plugin.json").write_text("{")
                elif kind == "dup_spelling":
                    write_run(root, f"0{n}")
            code, _, err = invoke(["--eval", "task_init", "--replay", str(root), "--results", str(self.results),
                                   "--overwrite"])
            want = disk_fault(root)
            with self.subTest(case=case):
                self.assertEqual(code == 2, want, err)
                self.assertEqual(code == 0, not want, err)
            shutil.rmtree(root)

    def test_over_budget_is_refused_by_plain_arithmetic(self):
        runs = 25
        self.assertGreater(runs * 0.05, 1.0)
        code, _, err = invoke(["--eval", "task_init", "--herd-tag", "HEAD", "--runs", str(runs), "--dry-run",
                               "--results", str(self.results), "--root", str(self.tmp / "runs")])
        self.assertEqual(code, 2, err)
        self.assertIn("over --max-usd", err)
        self.assertFalse((self.tmp / "runs").exists())


if __name__ == "__main__":
    unittest.main()
