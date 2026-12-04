"""Issue #311: the program the one-bad-part attack runs. `unrunnable`: a passing added test file next to a test file
that cannot be imported. Exit 1 when the rule refuses (names the broken file), exit 0 when it does not."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from tests.added_runner_case import run  # noqa: E402
from tests.added_tests_case import PASS, named, problems  # noqa: E402

BROKEN = "import no_such_module_for_issue_311\n" + PASS

def runner(mode):
    """Issue #330. `twice`: herd.toml gives [test] command twice. `pytest-broken`: in a pytest repository, a file that
    cannot be loaded next to a passing one. Exit 1 when the rule refuses exactly that."""
    if mode == "twice":
        probs = run(toml=["[test]", 'command = "pytest"', 'command = "true"'], add=[("tests/test_ok.py", "pass")])[0]
        good = len(probs) == 1 and probs[0].startswith("herd.toml:")
    else:
        probs = run(add=[("tests/test_ok.py", "pass"), ("tests/test_broken.py", "broken")])[0]
        good = named(probs) == ["tests/test_broken.py"]
    print("\n".join(probs) or "ok", file=sys.stderr)
    return 1 if good else 0


if __name__ == "__main__":
    if sys.argv[1:] in (["twice"], ["pytest-broken"]):
        sys.exit(runner(sys.argv[1]))
    if sys.argv[1:] != ["unrunnable"]:
        print("usage: python3 tests/refuse_added_tests.py unrunnable|twice|pytest-broken", file=sys.stderr)
        sys.exit(2)
    lines = problems({}, {"tests/test_ok.py": PASS, "tests/test_broken.py": BROKEN})
    print("\n".join(lines) or "ok", file=sys.stderr)  # a refusal shows its reason on stderr
    sys.exit(1 if "tests/test_broken.py" in named(lines) and "tests/test_ok.py" not in named(lines) else 0)
