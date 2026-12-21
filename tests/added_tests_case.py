"""Issue #311: the added-test rule on a scenario in a private git repository. Shared by tests.test_added_tests and by the
example command of the attacks: `python3 tests/added_tests_case.py <scenario.in>`. A scenario has one line per test
file, `add|change <path> pass|fail`: `change` files are committed as passing tests before `herd init`, then written.
The command prints `refused <path>` for each failing file, sorted, or `ok`."""
import re
import subprocess
import sys
import tempfile
from pathlib import Path

PLUGIN_DIR = Path(__file__).resolve().parent.parent / "plugin"
if str(PLUGIN_DIR) not in sys.path:
    sys.path.insert(0, str(PLUGIN_DIR))

from scripts import herd  # noqa: E402

BODY = "import unittest\n\nclass T(unittest.TestCase):\n    def test_x(self):\n        self.assertTrue({})\n"
PASS = BODY.format("True") + '\nif __name__ == "__main__":\n    unittest.main()\n'
FAIL = BODY.format("False") + '\nif __name__ == "__main__":\n    unittest.main()\n'
NAMED = re.compile(r"^added test file (\S+) fails")


def git(root, *args):
    return subprocess.run(["git", "-c", "user.name=herd-test", "-c", "user.email=herd-test@example.invalid",
                           "-c", "commit.gpgsign=false", *args], cwd=root, check=True, capture_output=True,
                          text=True).stdout


def _write(root, path, text):
    p = Path(root) / path
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(text if isinstance(text, bytes) else text.encode())


def problems(base, added, committed=None, defer=None):
    """herd.added_tests_failing in a private repository: `base` files are committed before the task (`head`),
    `committed` files are committed by the task, `added` files are written and not committed. Each value is text
    or bytes. Returns the problem lines."""
    with tempfile.TemporaryDirectory() as tmp:
        git(tmp, "init", "-q")
        for path, text in base.items():
            _write(tmp, path, text)
        git(tmp, "add", "-A")
        git(tmp, "commit", "-q", "--allow-empty", "-m", "base")
        head = git(tmp, "rev-parse", "HEAD").strip()
        for path, text in (committed or {}).items():
            _write(tmp, path, text)
        if committed:
            git(tmp, "add", "-A")
            git(tmp, "commit", "-q", "-m", "task")
        for path, text in added.items():
            _write(tmp, path, text)
        return herd.added_tests_failing(tmp, {"head": head}, defer)


def named(lines):
    """The file paths the problem lines name, in order."""
    return [m.group(1) for m in (NAMED.match(x) for x in lines) if m]


def scenario(path):
    """The problem lines for a scenario file (see the module doc)."""
    base, added = {}, {}
    for line in Path(path).read_text().splitlines():
        if not line.strip():
            continue
        op, file, outcome = line.split()
        text = PASS if outcome == "pass" else FAIL
        if op == "change":
            base[file] = PASS
        added[file] = text
    return problems(base, added)


def main(argv):
    lines = scenario(argv[1])
    for f in named(lines):
        print(f"refused {f}")
    if not named(lines):
        print("ok")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
