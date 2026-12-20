import os
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import supervise_cloud  # noqa: E402


class CloudSupervision(unittest.TestCase):
    def test_budget_refused_before_launch(self):
        result = subprocess.run([sys.executable, supervise_cloud.__file__, "--allow-file", "greet.txt",
                                 "--max-tokens", "5", "hello"], capture_output=True, text=True)
        self.assertEqual(result.returncode, 2)
        self.assertIn("cannot enforce a token limit", result.stderr)

    def test_retry_and_acceptance_use_existing_supervisor(self):
        with patch.object(sys, "argv", ["supervise_cloud", "--allow-file", "greet.txt", "--attempts", "2",
                                       "--acceptance", "../hidden", "--acceptance-cmd", "run-check",
                                       "--env", "example", "Create greeting"]), patch.object(os, "execv") as launch:
            supervise_cloud.main()
        _, argv = launch.call_args.args
        self.assertEqual(argv[2:11], ["supervise", "--attempts", "2", "--acceptance", "../hidden",
                                     "--acceptance-cmd", "run-check", "--prompt", "Create greeting"])
        self.assertEqual(argv[-6:], ["--env", "example", "--allow-file", "greet.txt", "--", "{prompt}"])
