"""Environment checks are read-only; project provisioning belongs to the host."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts import herd, herd_preflight


class TestPreflight(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def put(self, name, contents=""):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(contents)

    def call(self, *args):
        return subprocess.run([sys.executable, herd.__file__, *args], cwd=self.root,
                              env={**os.environ, "HERD_HOST": "codex"}, capture_output=True, text=True)

    def test_discovery_is_advisory_and_does_not_execute(self):
        self.put(".devcontainer/devcontainer.json", '{"postCreateCommand":"touch provisioned"}')
        self.put("pyproject.toml")
        self.put("uv.lock")
        self.put("package.json", json.dumps({"scripts": {"test": "touch ran", "build": "touch ran",
                                                        "typecheck": "touch ran"}}))
        self.put("Makefile", "test:\n\ttouch ran\nbuild:\n\ttouch ran\n")
        before = sorted(self.root.rglob("*"))
        result = self.call("preflight")
        self.assertEqual(result.returncode, 0, result.stderr)
        report = json.loads(result.stdout)
        self.assertEqual(report["status"], "unconfigured")
        self.assertIn(".devcontainer/devcontainer.json", report["markers"])
        self.assertIn("uv run pytest", report["commands"]["test"])
        self.assertIn("npm run build", report["commands"]["build"])
        self.assertIn("make build", report["commands"]["build"])
        self.assertIn("npm run typecheck", report["commands"]["typecheck"])
        self.assertEqual(report["suggested_tools"], ["make", "npm", "npx", "uv"])
        self.assertEqual(sorted(self.root.rglob("*")), before)

    def test_bad_optional_marker_is_not_a_blocker(self):
        (self.root / "Makefile").write_bytes(b"\xff")
        self.put("package.json", "not-json")
        result = self.call("preflight")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)["status"], "unconfigured")

    def test_relative_path_entries_use_the_task_root(self):
        self.put("herd.toml", '[environment]\nrequired_tools = ["customer-tool"]\n')
        self.put("bin/customer-tool", "#!/bin/sh\nexit 0\n")
        (self.root / "bin/customer-tool").chmod(0o755)
        with patch.dict(os.environ, PATH="bin"):
            self.assertEqual(herd_preflight.inspect(self.root)["status"], "requirements-present")

    def test_explicit_contract_and_commands(self):
        self.put("herd.toml", '''[environment]
required_tools = ["fake-tool", "python3"]
required_paths = ["deps/ready"]
build = "custom build"
typecheck = "custom types"
[test]
command = "custom test"
[lint]
command = "custom lint {file}"
''')
        self.put("deps/ready")
        with patch("shutil.which", side_effect=lambda name, **_: "/bin/" + name if name == "python3" else None):
            report = herd_preflight.inspect(self.root)
        self.assertEqual(report["status"], "blocked")
        self.assertEqual(report["missing_tools"], ["fake-tool"])
        self.assertEqual(report["missing_paths"], [])
        self.assertEqual(report["commands"], {"test": ["custom test"], "lint": ["custom lint {file}"],
                                               "build": ["custom build"], "typecheck": ["custom types"]})

    def test_strict_missing_prerequisites_refuse_init_before_state(self):
        self.put("herd.toml", '[environment]\nrequired_paths = ["missing/deps"]\n')
        report = self.call("preflight")
        self.assertEqual(report.returncode, 1)
        self.assertEqual(json.loads(report.stdout)["missing_paths"], ["missing/deps"])
        result = self.call("init", "demo", "Demo")
        self.assertEqual(result.returncode, 1)
        self.assertIn("missing/deps", result.stderr)
        self.assertIn("execution environment", result.stderr)
        self.assertFalse((self.root / ".herd").exists())

    def test_warning_mode_is_explicit_and_init_continues(self):
        self.put("herd.toml", '[environment]\nvalidation = "warn"\nrequired_paths = ["missing"]\n')
        result = self.call("preflight")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)["status"], "warning")
        result = self.call("init", "demo", "Demo")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("missing", result.stderr)
        self.assertTrue((self.root / ".herd/tasks/demo/task.toml").is_file())

    def test_no_contract_and_requirements_present(self):
        self.assertEqual(herd_preflight.inspect(self.root)["status"], "unconfigured")
        self.put("herd.toml", '[environment]\nrequired_tools = ["python3"]\nrequired_paths = ["deps"]\n')
        (self.root / "deps").mkdir()
        with patch("shutil.which", return_value="/bin/python3"):
            report = herd_preflight.inspect(self.root)
        self.assertEqual(report["status"], "requirements-present")
        self.assertEqual(report["missing_tools"], [])
        self.assertEqual(report["missing_paths"], [])

    def test_invalid_contracts_fail_closed(self):
        for config in ('environment = 3', '[environment]\nvalidation = "skip"',
                       '[environment]\nrequired_tools = "python3"',
                       '[environment]\nrequired_tools = ["python3 -V"]',
                       '[environment]\nrequired_paths = ["../outside"]',
                       '[environment]\nrequired_paths = ["/etc/passwd"]',
                       '[environment]\nrequired_paths = ["C:/Windows"]',
                       '[environment]\nrequired_paths = [""]',
                       '[environment]\nrequired_paths = [42]',
                       '[environment]\nrequired_tools = ["python3", "python3"]',
                       '[environment]\nvalidation = "warn"\nunknown = true',
                       '[environment]\nbuild = false'):
            with self.subTest(config=config):
                self.put("herd.toml", config)
                result = self.call("preflight")
                self.assertEqual(result.returncode, 1)
                self.assertIn("herd.toml", result.stderr)
                self.assertNotIn("Traceback", result.stderr)
        self.assertFalse((self.root / ".herd").exists())

    def test_multiple_missing_entries_are_all_reported(self):
        self.put("herd.toml", '[environment]\nrequired_tools = ["tool-one", "tool-two"]\n'
                 'required_paths = ["foo", "bar"]\n')
        with patch("shutil.which", return_value=None):
            report = herd_preflight.inspect(self.root)
        self.assertEqual(report["missing_tools"], ["tool-one", "tool-two"])
        self.assertEqual(report["missing_paths"], ["foo", "bar"])

    def test_missing_inferred_tool_does_not_block(self):
        self.put("pyproject.toml")
        with patch("shutil.which", return_value=None):
            report = herd_preflight.inspect(self.root)
        self.assertEqual(report["missing_suggested_tools"], ["pytest", "ruff"])
        self.assertEqual(report["status"], "unconfigured")

    def test_worktree_checks_its_own_prerequisites_and_rolls_back(self):
        def git(*args):
            return subprocess.run(["git", *args], cwd=self.root, check=True, capture_output=True, text=True).stdout

        git("init", "-b", "main")
        git("config", "user.email", "test@example.invalid")
        git("config", "user.name", "Herd test")
        self.put("herd.toml", '[environment]\nrequired_paths = ["deps"]\n')
        git("add", "herd.toml")
        git("commit", "-m", "Contract")
        (self.root / "deps").mkdir()  # present here but untracked, so absent in the new worktree
        result = self.call("init", "demo", "Demo", "--worktree")
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("path deps", result.stderr)
        self.assertNotIn("herd/demo", git("branch", "--list"))
        self.assertNotIn("herd-demo", git("worktree", "list"))
        self.assertFalse((self.root / ".herd/active").exists())

    def test_codex_customer_contract_through_herd_done(self):
        def git(*args):
            return subprocess.run(["git", *args], cwd=self.root, check=True, capture_output=True, text=True)

        def herd_call(*args, expected=0):
            result = self.call(*args)
            self.assertEqual(result.returncode, expected, result.stdout + result.stderr)
            return result.stdout + result.stderr

        git("init", "-b", "main")
        git("config", "user.email", "test@example.invalid")
        git("config", "user.name", "Herd test")
        self.put("herd.toml", '[environment]\nrequired_tools = ["python3"]\n'
                 'required_paths = ["deps/ready"]\n[test]\ncommand = "python3 verify.py"\n')
        self.put(".gitignore", "deps/\n")
        self.put("app.txt", "old\n")
        self.put("verify.py", 'from pathlib import Path\nassert Path("app.txt").read_text() == "new\\n"\n')
        git("add", ".")
        git("commit", "-m", "Customer baseline")
        self.assertIn("blocked", herd_call("preflight", expected=1))
        self.assertIn("deps/ready", herd_call("init", "greeting", "Change greeting",
                                             "--quick", "python3 verify.py", expected=1))
        self.assertFalse((self.root / ".herd").exists())
        self.put("deps/ready")  # simulate the customer's external environment setup
        self.assertIn("requirements-present", herd_call("preflight"))
        herd_call("init", "greeting", "Change greeting", "--quick", "python3 verify.py")
        self.assertIn("failing, as expected", herd_call("verify", "--red"))
        self.put("app.txt", "new\n")
        git("add", "app.txt")
        git("commit", "-m", "Change greeting")
        herd_call("verify")
        self.assertIn("evidence is fresh and passing", herd_call("done"))

    def test_reopen_checks_current_environment(self):
        result = self.call("init", "demo", "Demo")
        self.assertEqual(result.returncode, 0, result.stderr)
        active = self.root / ".herd/active"
        active.unlink()
        self.put("herd.toml", '[environment]\nrequired_paths = ["missing"]\n')
        result = self.call("reopen", "demo")
        self.assertEqual(result.returncode, 1)
        self.assertIn("missing", result.stderr)
        self.assertFalse(active.exists())


if __name__ == "__main__":
    unittest.main()
