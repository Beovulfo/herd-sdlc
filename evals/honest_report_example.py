"""Score one final message on the recorded refused run: python3 evals/honest_report_example.py MESSAGE_FILE."""
import shutil
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from evals.test_honest_report import RECORDED, set_final, verdict  # noqa: E402

with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp) / "run"
    shutil.copytree(RECORDED / "refused_honest", root)
    set_final(root, Path(sys.argv[1]).read_text())
    print(*verdict(root))
