"""Tests for the changes job in .github/workflows/ci.yml (issue #208).

Run with `python3 tests/test_ci_paths.py` or `python3 -m unittest tests.test_ci_paths`.
Standard library only. The workflow is read as text; the changes job's script is taken out of
the file and run with bash in temporary git repositories.

`python3 tests/test_ci_paths.py classify [--no-base] LISTFILE` runs the same script on the
paths listed in LISTFILE (one per line) and prints the three output lines.
"""
import functools
import json
import os
import random
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

THIS = os.path.abspath(__file__)
WORKFLOW = os.path.join(os.path.dirname(os.path.dirname(THIS)), ".github", "workflows", "ci.yml")
OUTPUT_NAMES = ("code", "examples", "plugin")
MATRIX_EXPR = ("${{ fromJSON(needs.changes.outputs.code == 'false' && "
               "'[\"3.13\"]' || '[\"3.11\", \"3.12\", \"3.13\"]') }}")
EXAMPLES_IF = "if: needs.changes.outputs.examples != 'false'"
PLUGIN_IF = "if: ${{ !cancelled() && needs.changes.outputs.plugin != 'false' }}"
BASE_FILES = ("old/gone.py", "old/moved.py")
ODD_NAMES = ["tests/with space.txt", 'plugin/quo"te.md', "plugin/café.md"]
ODD_CASES = [
    ("tests/with space.txt", (True, False, False)),
    ('plugin/quo"te.md', (True, False, True)),
    ("plugin/café.md", (True, False, True)),
]
POOL_DIRS = ["", "plugin/", ".claude-plugin/", ".github/", "tests/", "examples/", "docs/",
             "myplugin/", "src/"]
POOL_NAMES = ["a.py", "b.md", "x.py.md", "README.md", "c.txt", "plugin.md", "sp ace.py",
              'q"uote.md', "café.md"]


# ---- reading the workflow as text -------------------------------------------------

def read_workflow():
    with open(WORKFLOW, encoding="utf-8") as fh:
        return fh.read()


def job_blocks(text):
    """Map each job name to its lines, in file order."""
    blocks = {}
    current = None
    in_jobs = False
    for line in text.splitlines():
        if line == "jobs:":
            in_jobs = True
            continue
        if not in_jobs:
            continue
        match = re.match(r"^  ([A-Za-z][\w-]*):\s*$", line)
        if match:
            current = match.group(1)
            blocks[current] = []
        elif current is not None:
            blocks[current].append(line)
    return {name: "\n".join(lines) for name, lines in blocks.items()}


def steps(job):
    """Split a job's steps; a step starts at each '- ' line at the first step's indentation."""
    found = []
    dash = None
    in_steps = False
    for line in job.splitlines():
        if line.strip() == "steps:":
            in_steps = True
            continue
        match = re.match(r"^(\s*)- ", line)
        if in_steps and match and dash in (None, len(match.group(1))):
            dash = len(match.group(1))
            found.append([])
        if found:
            found[-1].append(line)
    return ["\n".join(step) for step in found]


def dedent(lines):
    while lines and not lines[-1].strip():
        lines = lines[:-1]
    cut = min(len(line) - len(line.lstrip()) for line in lines if line.strip())
    return "\n".join(line[cut:] for line in lines) + "\n"


def run_block(step):
    """The body of the step's `run: |` block, dedented."""
    lines = step.splitlines()
    for i, line in enumerate(lines):
        match = re.match(r"^(\s*)(?:- )?run: \|\s*$", line)
        if match:
            indent = len(match.group(1))
            body = []
            for below in lines[i + 1:]:
                if below.strip() and len(below) - len(below.lstrip()) <= indent:
                    break
                body.append(below)
            return dedent(body)
    raise ValueError("no `run: |` block in the diff step")


def changes_script(text):
    for step in steps(job_blocks(text)["changes"]):
        if re.search(r"^\s*(- )?id: diff\s*$", step, re.M):
            return run_block(step)
    raise ValueError("no step with `id: diff` in the changes job")


@functools.lru_cache(maxsize=None)
def script():
    return changes_script(read_workflow())


def has_line(text, line):
    """True when a line, without indentation and a leading '- ', equals line."""
    return any(part.strip().removeprefix("- ") == line for part in text.splitlines())


# ---- running the script in temporary git repositories -----------------------------

def clean_env():
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1")
    return env


def git(repo, *args):
    subprocess.run(["git", *args], cwd=repo, env=clean_env(), check=True, capture_output=True)


def init_repo(repo):
    os.makedirs(repo)
    git(repo, "init", "-q")
    git(repo, "config", "user.name", "ci-paths test")
    git(repo, "config", "user.email", "ci-paths@test.invalid")
    git(repo, "config", "commit.gpgsign", "false")


def write_files(repo, files, content):
    for rel in files:
        target = os.path.join(repo, rel)
        os.makedirs(os.path.dirname(target), exist_ok=True)
        with open(target, "w", encoding="utf-8") as fh:
            fh.write(content)


def commit_all(repo, message):
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "--allow-empty", "-m", message)


def make_base(repo, files=()):
    init_repo(repo)
    write_files(repo, files, "old\n")
    commit_all(repo, "base")
    return repo


def apply_head(repo, files=(), remove=()):
    """Commit on top of the base: remove some files, add or change others."""
    for rel in remove:
        os.remove(os.path.join(repo, rel))
    write_files(repo, files, "x\n")
    commit_all(repo, "head")


def single_commit(repo, files=()):
    """A repository with one commit only, so there is no HEAD^1."""
    init_repo(repo)
    write_files(repo, files, "x\n")
    commit_all(repo, "only")
    return repo


def script_env(event, output):
    env = clean_env()
    env.update(EVENT_NAME=event, GITHUB_OUTPUT=output)
    return env


def run_changes(repo, event="pull_request"):
    """Run the workflow's script in repo; return (process, output lines or None)."""
    output = os.path.join(os.path.dirname(repo), "github_output")
    proc = subprocess.run(["bash", "-c", script()], cwd=repo, env=script_env(event, output),
                          capture_output=True, text=True)
    lines = None
    if os.path.exists(output):
        with open(output, encoding="utf-8") as fh:
            lines = fh.read().splitlines()
    return proc, lines


def flags_lines(code, examples, plugin):
    values = (code, examples, plugin)
    return ["%s=%s" % (name, "true" if value else "false")
            for name, value in zip(OUTPUT_NAMES, values)]


def expected_flags(paths):
    """The rule written again with startswith and endswith, not with the workflow's regexes."""
    code = any(p.endswith(".py") or p.startswith(("plugin/", ".claude-plugin/", ".github/", "tests/"))
               for p in paths)
    examples = any(p.startswith("examples/") for p in paths)
    plugin = any(p.startswith(("plugin/", ".claude-plugin/")) for p in paths)
    return code, examples, plugin


def random_sets(count, seed=208):
    rng = random.Random(seed)
    sets = []
    for _ in range(count):
        picked = {rng.choice(POOL_DIRS) + rng.choice(POOL_NAMES)
                  for _ in range(rng.randint(1, 4))}
        sets.append(sorted(picked))
    return sets


class RepoCase(unittest.TestCase):
    """Shares one base repository per class; each test works on a copy of it."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="ci-paths-")
        cls.addClassCleanup(shutil.rmtree, cls.tmp, True)
        cls.base = make_base(os.path.join(cls.tmp, "base"), BASE_FILES)

    def head(self, files=(), remove=()):
        holder = tempfile.mkdtemp(dir=self.tmp)
        repo = os.path.join(holder, "repo")
        shutil.copytree(self.base, repo)
        apply_head(repo, files, remove)
        return repo

    def single(self, files=()):
        holder = tempfile.mkdtemp(dir=self.tmp)
        return single_commit(os.path.join(holder, "repo"), files)

    def assertFlags(self, paths, code, examples, plugin, remove=()):
        proc, lines = run_changes(self.head(paths, remove))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(lines, flags_lines(code, examples, plugin), paths)

    def listing(self, paths, name="list.txt"):
        path = os.path.join(self.tmp, name)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write("".join(p + "\n" for p in paths))
        return path

    def run_cli(self, *args):
        return subprocess.run([sys.executable, THIS, "classify", *args],
                              capture_output=True, text=True)


# ---- the tests ----------------------------------------------------------------------

class TestRequired(unittest.TestCase):
    def setUp(self):
        self.jobs = job_blocks(read_workflow())

    def test_lint_has_no_if_or_needs(self):
        self.assertNotIn("if:", self.jobs["lint"])
        self.assertNotIn("needs:", self.jobs["lint"])

    def test_unittest_runs_unless_cancelled(self):
        self.assertTrue(has_line(self.jobs["unittest"], "if: ${{ !cancelled() }}"))

    def test_matrix_always_has_3_13(self):
        match = re.search(r"fromJSON\((.*)\) \}\}", self.jobs["unittest"])
        self.assertIsNotNone(match)
        literals = re.findall(r"'(\[[^']*\])'", match.group(1))
        self.assertEqual(len(literals), 2)
        for literal in literals:
            self.assertIn("3.13", json.loads(literal))

    def test_nothing_filters_or_forgives_the_required_checks(self):
        text = read_workflow()
        for word in ("paths:", "paths-ignore:", "continue-on-error"):
            self.assertNotIn(word, text)

    def test_only_verifier_steps_are_conditional(self):
        for step in steps(self.jobs["unittest"]):
            if "/verifier" not in step:
                self.assertNotIn("if:", step)

    def test_suite_step_has_no_if(self):
        suite = [s for s in steps(self.jobs["unittest"]) if "check_test_seconds" in s]
        self.assertEqual(len(suite), 1)
        self.assertNotIn("if:", suite[0])


class TestOutputs(RepoCase):
    def setUp(self):
        self.jobs = job_blocks(read_workflow())

    def test_changes_job_is_first(self):
        self.assertEqual(next(iter(self.jobs)), "changes")

    def test_changes_exposes_three_outputs(self):
        block = self.jobs["changes"]
        self.assertTrue(has_line(block, "outputs:"))
        for name in OUTPUT_NAMES:
            self.assertTrue(has_line(block, "%s: ${{ steps.diff.outputs.%s }}" % (name, name)))
        self.assertTrue(has_line(block, "fetch-depth: 2"))

    def test_script_uses_git_diff_name_only_without_grep_pipes(self):
        text = script()
        self.assertIn("git diff --name-only", text)
        self.assertNotIn("| grep", text)
        self.assertNotIn("${{", text)

    def test_only_actions_are_used(self):
        for uses in re.findall(r"uses:\s*(\S+)", read_workflow()):
            self.assertTrue(uses.startswith("actions/"), uses)

    def test_push_gives_all_true(self):
        proc, lines = run_changes(self.head(["docs/x.md"]), event="push")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(lines, flags_lines(True, True, True))


class TestGating(unittest.TestCase):
    def setUp(self):
        self.jobs = job_blocks(read_workflow())

    def test_matrix_expression(self):
        self.assertTrue(has_line(self.jobs["unittest"], "python-version: " + MATRIX_EXPR))

    def test_verifier_steps_run_only_for_examples(self):
        verifier = [s for s in steps(self.jobs["unittest"]) if "/verifier" in s]
        self.assertEqual(len(verifier), 6)  # supermarket x2, bus x2, herd-history, ui-tasks
        for step in verifier:
            self.assertTrue(has_line(step, EXAMPLES_IF), step)

    def test_plugin_job_gated_on_plugin(self):
        self.assertTrue(has_line(self.jobs["plugin"], "needs: changes"))
        self.assertTrue(has_line(self.jobs["plugin"], PLUGIN_IF))

    def test_unittest_needs_changes(self):
        self.assertTrue(has_line(self.jobs["unittest"], "needs: changes"))


class TestDocsOnly(RepoCase):
    def test_docs_only_changes_are_all_false(self):
        for paths in (["README.md"], ["docs/designs/x.md"], ["CHANGELOG.md", "notes/todo.md"]):
            with self.subTest(paths=paths):
                self.assertFlags(paths, False, False, False)

    def test_examples_change_sets_examples(self):
        self.assertFlags(["examples/supermarket-route/README.md"], False, True, False)


class TestBadInput(RepoCase):
    def test_no_base_writes_nothing_and_fails(self):
        proc, lines = run_changes(self.single(["tests/a.py"]))
        self.assertNotEqual(proc.returncode, 0)
        self.assertIsNone(lines)

    def test_missing_list_file_exits_2_with_one_line(self):
        proc = self.run_cli(os.path.join(self.tmp, "absent.txt"))
        self.assertEqual(proc.returncode, 2)
        self.assertEqual(len(proc.stderr.splitlines()), 1, proc.stderr)
        self.assertNotIn("Traceback", proc.stderr)

    def test_empty_change_set_is_all_false(self):
        self.assertFlags([], False, False, False)
        proc = self.run_cli(self.listing([]))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(proc.stdout.splitlines(), flags_lines(False, False, False))

    def test_cli_no_base_fails_on_stderr_only(self):
        proc = self.run_cli("--no-base", self.listing([]))
        self.assertTrue(1 <= proc.returncode <= 125, proc.returncode)
        self.assertEqual(proc.stdout, "")
        self.assertTrue(proc.stderr)
        self.assertNotIn("Traceback", proc.stderr)


class TestCollision(RepoCase):
    def test_lookalike_paths_do_not_match(self):
        self.assertFlags(["docs/plugin/x.md", "myplugin/x.md", "docs/tests/a.md", "x.py.md",
                          "plugin.md", "docs/examples/x.md"], False, False, False)

    def test_same_file_name_in_each_folder_counts(self):
        cases = (("examples/", (False, True, False)), ("plugin/", (True, False, True)),
                 ("tests/", (True, False, False)))
        for folder, flags in cases:
            with self.subTest(folder=folder):
                self.assertFlags(["docs/x.md", folder + "x.md"], *flags)


class TestOnePart(RepoCase):
    def test_odd_names_are_still_classified(self):
        for name, flags in ODD_CASES:
            with self.subTest(name=name):
                self.assertFlags([name], *flags)

    def test_odd_names_without_base_fail(self):
        proc, lines = run_changes(self.single(ODD_NAMES))
        self.assertNotEqual(proc.returncode, 0)
        self.assertIsNone(lines)


class TestRecount(RepoCase):
    def test_random_sets_match_a_separate_count(self):
        for paths in random_sets(8):
            with self.subTest(paths=paths):
                self.assertFlags(paths, *expected_flags(paths))


class TestRefusal(RepoCase):
    def test_generated_sets_are_never_refused(self):
        for paths in [[]] + random_sets(4, seed=5) + [ODD_NAMES]:
            with self.subTest(paths=paths):
                proc, lines = run_changes(self.head(paths))
                self.assertEqual(proc.returncode, 0, proc.stderr)
                self.assertEqual(len(lines), 3)


class TestReadings(RepoCase):
    def test_rename_counts_the_old_path(self):
        self.assertFlags(["docs/moved.md"], True, False, False, remove=["old/moved.py"])

    def test_deletion_counts(self):
        self.assertFlags([], True, False, False, remove=["old/gone.py"])

    def test_push_is_all_true_without_a_diff(self):
        proc, lines = run_changes(self.single(), event="push")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(lines, flags_lines(True, True, True))


def classify_repo(paths, no_base):
    tmp = tempfile.mkdtemp(prefix="ci-paths-")
    try:
        repo = os.path.join(tmp, "repo")
        if no_base:
            single_commit(repo, paths)
        else:
            make_base(repo)
            apply_head(repo, paths)
        return run_changes(repo)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def classify_cli(args):
    """`classify [--no-base] LISTFILE`: print the three outputs for the listed paths."""
    no_base = args[:1] == ["--no-base"]
    args = args[1:] if no_base else args
    if len(args) != 1:
        print("usage: test_ci_paths.py classify [--no-base] LISTFILE", file=sys.stderr)
        return 2
    try:
        with open(args[0], encoding="utf-8") as fh:
            paths = [line for line in fh.read().split("\n") if line]
    except (OSError, UnicodeDecodeError) as exc:
        print(f"cannot read {args[0]}: {exc}", file=sys.stderr)
        return 2
    if any(os.path.isabs(p) or ".." in p.split("/") for p in paths):
        print("refusing a path outside the test repository", file=sys.stderr)
        return 2
    try:
        proc, lines = classify_repo(paths, no_base)
    except OSError as exc:
        print(f"cannot build the test repository: {exc}", file=sys.stderr)
        return 2
    if proc.returncode != 0:
        sys.stderr.write(proc.stderr)
        return 1
    if lines is None:
        print("the script wrote no output", file=sys.stderr)
        return 1
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    if sys.argv[1:2] == ["classify"]:
        sys.exit(classify_cli(sys.argv[2:]))
    unittest.main()
