"""`python3 -m tests.hook_verdict <file>`: run `herd guard` on one PreToolUse hook input, as an interactive session
would (no CLAUDE_CODE_ENTRYPOINT), and print `allow` or `deny`."""
import os
import subprocess
import sys
import tempfile
from pathlib import Path

HERD = Path(__file__).resolve().parent.parent / "plugin/scripts/herd.py"

env = {k: v for k, v in os.environ.items() if k != "CLAUDE_CODE_ENTRYPOINT"}
with tempfile.TemporaryDirectory() as tmp:
    run = subprocess.run([sys.executable, str(HERD), "guard"], input=Path(sys.argv[1]).read_text(), cwd=tmp, env=env,
                         capture_output=True, text=True, check=True)
print("deny" if '"deny"' in run.stdout else "allow")
