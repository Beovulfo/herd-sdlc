"""`herd supervise --acceptance DIR --acceptance-cmd CMD` (issue #386): tests the builder never sees, run after the
agent exits in a copy of its tree, decide done together with done_problems(). tests/supervise_agent.py is the agent;
no model is called."""
import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from scripts import herd, herd_supervise
from tests import test_supervise as S

ACCEPT = '''import unittest
from pathlib import Path


class Greeting(unittest.TestCase):
    def test_greeting(self):
        self.assertEqual(Path("greet.txt").read_text(), "hello")
'''
CMD = f"{sys.executable} -m unittest test_accept -v"


def snapshot(root):
    """Every file of the checkout but .git, with its bytes (Herd's own records under .herd/ included)."""
    return {str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(root.rglob("*"))
            if p.is_file() and ".git" not in p.relative_to(root).parts}


class Base(S.Base):
    def setUp(self):
        super().setUp()
        hidden = tempfile.TemporaryDirectory()  # outside the repository
        self.addCleanup(hidden.cleanup)
        self.hidden = Path(hidden.name)
        (self.hidden / "test_accept.py").write_text(ACCEPT)

    def supervise(self, scenario, **kw):
        return herd_supervise.run(herd, self.root, S.agent(scenario) + ["{prompt}"], stdio=subprocess.DEVNULL,
                                  acceptance=self.hidden, acceptance_cmd=CMD, **kw)

    def recorded(self):
        return json.loads((herd._dir(self.root, "t1") / "acceptance.json").read_text())


class TestWrongButGreen(Base):
    """A plausible wrong build passes `herd done` but fails acceptance: incomplete, exit 1, the test named."""

    def test_incomplete(self):
        r = self.supervise("greet-wrong")
        self.assertEqual(herd.done_problems(self.root, "t1"), [])  # `herd done` would say done
        self.assertEqual(r["verdict"], "incomplete")
        self.assertEqual(herd_supervise.exit_code(r), 1)
        self.assertEqual(r["problems"], ["hidden acceptance tests failed: test_greeting"])
        acc = self.recorded()
        self.assertEqual((acc["passed"], acc["failing"], acc["command"]), (False, ["test_greeting"], CMD))
        self.assertEqual(acc["dir_sha256"], herd_supervise.dir_hash(self.hidden))
        self.assertNotIn("assertEqual", json.dumps(r))  # names only, no test source

    def test_cli(self):
        p = self.cli("--acceptance", str(self.hidden), "--acceptance-cmd", CMD, "--", *S.agent("greet-wrong"))
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertIn("hidden acceptance tests failed: test_greeting", p.stdout)
        self.assertIn("acceptance: failed", p.stdout)


class TestCorrect(Base):
    def test_complete(self):
        r = self.supervise("greet-right")
        self.assertEqual((r["verdict"], r["problems"]), ("complete", []))
        self.assertEqual((self.recorded()["passed"], self.recorded()["failing"]), (True, []))


class TestIsolation(Base):
    """The acceptance files are never in the checkout, and the acceptance run leaves it byte for byte as it was."""

    def test_checkout_untouched(self):
        seen, real = [], herd_supervise.accept

        def watched(root, adir, cmd, timeout=herd_supervise.ACCEPT_TIMEOUT, **kw):
            before = snapshot(Path(root))
            seen.append(sorted(p.name for p in Path(root).rglob("test_accept.py")))
            out = real(root, adir, cmd, timeout, **kw)
            self.assertEqual(snapshot(Path(root)), before)
            return out

        with mock.patch.object(herd_supervise, "accept", watched):
            r = self.supervise("greet-wrong")
        self.assertEqual((seen, r["verdict"]), ([[]], "incomplete"))
        self.assertEqual(list(self.root.rglob("test_accept.py")), [])

    def test_inside_the_repository_refused(self):
        inside = self.root / "hidden"
        inside.mkdir()
        p = self.cli("--acceptance", str(inside), "--acceptance-cmd", CMD, "--", *S.agent("greet-right"))
        self.assertEqual(p.returncode, 2)
        self.assertIn("inside the repository", p.stderr)

    def test_both_options_needed(self):
        p = self.cli("--acceptance", str(self.hidden), "--", *S.agent("greet-right"))
        self.assertEqual(p.returncode, 2)


class TestGuarded(Base):
    """acceptance.json and supervise.json are Herd's state: an agent's edit is denied."""

    def test_denied(self):
        herd.init_task(self.root, "t1", "a task", request="a task")
        for name in ("acceptance.json", "supervise.json"):
            path = str(self.root / ".herd/tasks/t1" / name)
            out = herd.guard(self.root, {"cwd": str(self.root), "tool_name": "Write", "tool_input": {"file_path": path}})
            self.assertEqual(out["hookSpecificOutput"]["permissionDecision"], "deny", name)


class TestNames(unittest.TestCase):
    def test_pytest_and_unittest_lines(self):
        out = ("FAIL: test_a (m.C.test_a)\nERROR: test_b (m.C.test_b)\n"
               "FAILED tests/test_x.py::test_c - assert 1 == 2\nERROR tests/test_x.py::test_d\nFAILED (failures=2)\n")
        names = sorted({a or b for a, b in herd_supervise.FAILED.findall(out)})
        self.assertEqual(names, ["test_a", "test_b", "tests/test_x.py::test_c", "tests/test_x.py::test_d"])


if __name__ == "__main__":
    unittest.main()
