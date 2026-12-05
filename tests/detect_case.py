"""Issue #332: the program the other-reading attack runs. Reads a scenario file with one file name per line, creates
those files empty in a private temporary folder, and prints `test: <cmd>` and `lint: <cmd>` of the python entry that
herd_detect.detect returns, or `test: none` when there is none. Exit 0 always; exit 2 on a usage error."""
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "plugin"))

from scripts import herd_detect  # noqa: E402


def main(scenario):
    names = [line.strip() for line in Path(scenario).read_text().splitlines() if line.strip()]
    with tempfile.TemporaryDirectory() as tmp:
        for name in names:
            (Path(tmp) / name).write_text("")
        python = {d["type"]: d for d in herd_detect.detect(tmp)}.get("python")
    if python is None:
        print("test: none")
    else:
        print(f"test: {python['test']}")
        print(f"lint: {python['lint']}")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print("usage: python3 tests/detect_case.py <scenario-file>", file=sys.stderr)
        sys.exit(2)
    main(sys.argv[1])
