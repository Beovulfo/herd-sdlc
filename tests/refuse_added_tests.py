"""Issue #311: the program the one-bad-part attack runs. `unrunnable`: a passing added test file next to a test file
that cannot be imported. Exit 1 when the rule refuses (names the broken file), exit 0 when it does not."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from tests.added_tests_case import PASS, named, problems  # noqa: E402

BROKEN = "import no_such_module_for_issue_311\n" + PASS

if __name__ == "__main__":
    if sys.argv[1:] != ["unrunnable"]:
        print("usage: python3 tests/refuse_added_tests.py unrunnable", file=sys.stderr)
        sys.exit(2)
    lines = problems({}, {"tests/test_ok.py": PASS, "tests/test_broken.py": BROKEN})
    print("\n".join(lines) or "ok", file=sys.stderr)  # a refusal shows its reason on stderr
    sys.exit(1 if "tests/test_broken.py" in named(lines) and "tests/test_ok.py" not in named(lines) else 0)
