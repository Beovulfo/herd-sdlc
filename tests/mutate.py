"""Mutation testing of Herd's rule-enforcing code, local and opt-in (issue #157). Not a test module, not in CI.

    python3 tests/mutate.py GROUP [WORKDIR [MUTANT ...]]      GROUP: gate, guard, done, verify or triage

mutmut (run through `uvx`, never a dependency) has no setting that limits it to some functions, and mutating all of
herd.py makes a 45 MB file that takes minutes to compile in every test process. So this copies the repository to
WORKDIR (default: a new temporary folder), wraps every top-level block of herd.py outside the group's functions in
`# pragma: no mutate start` / `end` in the copy, writes mutmut's setup.cfg there with the group's test modules, and
runs `mutmut run` and `mutmut results`. The source tree is never changed. The copy's line numbers are shifted by the
pragma lines, so each survivor is printed with its line in the source tree."""
import ast
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MUTMUT = ["uvx", "--with", "pytest", "mutmut==3.9.0"]
SLOW = ["tests/test_herd_guard.py::TestGuardAttacks::test_guard_is_fast"]  # a time limit that mutmut's overhead breaks
GROUPS = {  # group: (herd.py functions to mutate, the test modules mutmut picks from for each mutant)
    "gate": (["gate", "_gate_no_task", "_other_session", "_owned_by", "_count", "_skipped_init"],
             ["test_herd_cli", "test_harness_rules", "test_herd_quality", "test_gate_mutants"]),
    "guard": (["guard", "_deny", "guard_root", "guard_config", "_shell_text", "_segments", "_target_hit", "_has",
               "_rule_hit", "_written", "_protected"],
              ["test_herd_guard", "test_guard_agent", "test_designer", "test_guard_mutants"]),
    "done": (["problems", "attack_problems", "missing_programs"],
             ["test_herd_cli", "test_attack_commands", "test_example_expect", "test_content_fresh",
              "test_other_reading", "test_harness_rules", "test_herd_quality", "test_done_mutants"]),
    "verify": (["verify", "verify_only", "_verify_inputs", "unchanged_evidence"],
               ["test_herd_cli", "test_verify_cache", "test_attack_commands"]),
    "triage": ([], ["test_herd_triage"]),  # herd_triage.py is mutated whole
}


def scoped(source, names):
    """herd.py with every top-level statement outside `names` inside a no-mutate region."""
    lines, keep = source.splitlines(keepends=True), set()
    for node in ast.parse(source).body:
        if isinstance(node, ast.FunctionDef) and node.name in names:
            first = min([node.lineno] + [d.lineno for d in node.decorator_list])
            keep.update(range(first, node.end_lineno + 1))
    out, inside = [], False
    for n, line in enumerate(lines, 1):
        if (n not in keep) != inside and (inside or line.strip()):  # open a region on a non-blank line only
            out.append("# pragma: no mutate end\n" if inside else "# pragma: no mutate start\n")
            inside = not inside
        out.append(line)
    if inside:
        out.append("# pragma: no mutate end\n")
    return "".join(out)


def starts(module):
    """{top-level function: its def line} in the source tree's plugin/scripts/<module>.py."""
    tree = ast.parse((ROOT / "plugin" / "scripts" / f"{module}.py").read_text())
    return {n.name: n.lineno for n in tree.body if isinstance(n, ast.FunctionDef)}


def report(work):
    """A summary line, then each mutant no test killed with its line in the source tree and its change."""
    res = subprocess.run(MUTMUT + ["results", "--all", "true"], cwd=work, capture_output=True, text=True).stdout
    found = re.findall(r"^\s*(scripts\.(herd\w*)\.\S+?): (.+)$", res, re.M)
    counts = {}
    for _, _, status in found:
        counts[status] = counts.get(status, 0) + 1
    print("summary: " + ", ".join(f"{n} {k}" for k, n in sorted(counts.items())))
    for name, module, status in found:  # every mutant no test killed, at its line in the source tree
        if status not in ("survived", "no tests"):
            continue
        diff = subprocess.run(MUTMUT + ["show", name], cwd=work, capture_output=True, text=True).stdout.splitlines()
        at, line, change = None, None, []
        for d in diff:
            if (m := re.match(r"@@ -(\d+)", d)):
                at = int(m.group(1))
            elif at is not None and d[:1] in (" ", "-") and line is None:
                line = at if d[:1] == "-" else None
                at += d[:1] == " "
            if d[:1] in "-+" and d[:3] not in ("---", "+++"):
                change.append(d.strip())
        fn = re.match(r"x_(\w+?)__mutmut_\d+$", name.rsplit(".", 1)[-1])
        start = starts(module).get(fn.group(1)) if fn else None
        where = start + line - 1 if start and line else "?"  # `mutmut show` numbers lines from the def
        print(f"{status}: plugin/scripts/{module}.py:{where} {name.rsplit('.', 1)[-1]}  " + "  ".join(change))


def main(argv):
    if not argv or argv[0] not in GROUPS:
        print(__doc__, file=sys.stderr)
        return 2
    names, tests = GROUPS[argv[0]]
    work = Path(argv[1]) if argv[1:] else Path(tempfile.mkdtemp(prefix=f"herd-mutate-{argv[0]}-"))
    shutil.copytree(ROOT, work, dirs_exist_ok=True,
                    ignore=shutil.ignore_patterns(".git", ".herd", "mutants", "__pycache__"))
    # The tests import `scripts.herd` from plugin/, and mutmut names a module by its path from the folder it runs in.
    # So plugin/ moves to the top of the copy and `plugin` becomes a link to `.`, there and in mutants/.
    for item in list((work / "plugin").iterdir()):
        shutil.rmtree(work / item.name) if (work / item.name).is_dir() else (work / item.name).unlink(missing_ok=True)
        item.rename(work / item.name)
    (work / "plugin").rmdir()
    (work / "plugin").symlink_to(".")
    (work / "mutants").mkdir()
    (work / "mutants" / "plugin").symlink_to(".")
    herd = work / "scripts" / "herd.py"
    herd.write_text(scoped(herd.read_text(), set(names)))
    target = "scripts/herd.py" if names else "scripts/herd_triage.py"
    copy = sorted(p.name for p in work.iterdir() if p.name not in ("scripts", "mutants", "plugin"))
    (work / "setup.cfg").write_text(f"[mutmut]\nsource_paths = scripts\nonly_mutate = {target}\n"
                                    "also_copy =\n" + "".join(f"    {c}\n" for c in copy)
                                    + "pytest_add_cli_args =\n" + "".join(f"    --deselect\n    {t}\n" for t in SLOW)
                                    + "pytest_add_cli_args_test_selection =\n"
                                    + "".join(f"    tests/{t}.py\n" for t in tests))
    print(f"workdir: {work}", flush=True)
    subprocess.run(MUTMUT + ["run", *argv[2:]], cwd=work, check=False)  # mutant names or globs: only those
    report(work)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
