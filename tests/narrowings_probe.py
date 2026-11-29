"""Run `herd check`, `herd verify` and the report on one task.toml fragment, in a throwaway project.

    python3 -m tests.narrowings_probe FRAGMENT   print the assumptions section
    python3 -m tests.narrowings_probe --refuse   a quote not in the request: herd check's exit status
"""
import os
import subprocess
import sys
import tempfile
from pathlib import Path

HERD = Path(__file__).resolve().parent.parent / "plugin" / "scripts" / "herd.py"
REQUEST = "Read the list of products (id:short name).\nPrint one line per product."
CRITERIA = '[[criteria]]\nid = "C1"\ntext = "t"\nsource = "agent-proposed"\ncheck = "python3 -c 1"\n'
HEADING = "Assumptions not in your request"


def project(root, fragment, request=REQUEST):
    """A project with one task; fragment is the top-level TOML under test."""
    def herd(*args):
        env = {k: v for k, v in os.environ.items() if not k.startswith("CLAUDE")}
        return subprocess.run([sys.executable, str(HERD), *args], cwd=root, capture_output=True, text=True, env=env)

    subprocess.run(["git", "init", "-q"], cwd=root, check=True)
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-q", "--allow-empty",
                    "-m", "init"], cwd=root, check=True)
    p = herd("init", "t1", "g", "--request", request)
    assert p.returncode == 0, p.stderr
    (Path(root) / ".herd/tasks/t1/task.toml").write_text(f'goal = "g"\n{fragment}\n{CRITERIA}')
    return herd


def main(argv):
    with tempfile.TemporaryDirectory() as root:
        if argv == ["--refuse"]:
            p = project(root, 'narrowings = [{limit = "id an integer", quote = "an integer id"}]')("check")
            sys.stderr.write(p.stderr)
            return p.returncode
        herd = project(root, Path(argv[0]).read_text())
        check = herd("check")
        if check.returncode:
            sys.stderr.write(check.stdout + check.stderr)
            return check.returncode
        sys.path.insert(0, str(HERD.parent))
        import herd as mod
        # the report `herd done` writes, without the verify and attack notes it also needs
        text = mod.report({"task": "t1", "goal": "g", "at": "now", "head": "0" * 40, "results": [],
                           "summary": {"passing": 0, "failing": 0, "unchecked": 0},
                           "assumptions": mod.assumptions(mod.load_task(Path(root), "t1"), REQUEST)}, [])
        section = text.split(f"## {HEADING}\n", 1)
        print(HEADING if len(section) == 2 else "no assumptions")
        for line in section[1].strip().split("\n\n")[0].splitlines() if len(section) == 2 else []:
            print(line)
        return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
