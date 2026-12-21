"""Behaviour evals on a Herd version: list them, run a scenario eval live, or replay stored runs.

  python3 evals/run.py --list
  python3 evals/run.py --eval NAME --herd-tag TAG [--runs N] [--max-usd 1] [--timeout 900] [--root DIR]
  python3 evals/run.py --eval NAME --replay [PATH]

A live run is N headless runs through examples/supermarket-route/verifier/run_leg.py. Results are written to
<results>/<version>/<eval>.json (live) or <eval>.replay.json (replay). See evals/README.md.
Exit codes: 0 written, 1 a scorer failed to return a verdict, 2 refused or bad input, 130 interrupted.
"""
import argparse
import json
import math
import os
import re
import shlex
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
VERIFIER = ROOT / "examples" / "supermarket-route" / "verifier"
for _path in (ROOT, VERIFIER):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

import run_leg  # noqa: E402
from evals import registry  # noqa: E402
from evals.runs import Run  # noqa: E402

DEFAULT_MODEL = "claude-haiku-5-5"
VERSION = re.compile(r"[0-9A-Za-z][0-9A-Za-z.+-]*")
RUN_NAME = re.compile(r"run-([0-9]+)(\.jsonl)?")
LOG_NAME = re.compile(r"run-([0-9]+)\.jsonl")


class Refused(Exception):
    """A refusal: exit 2, one line on stderr, nothing written."""


class ScorerFault(Exception):
    """A scorer raised or returned the wrong shape: exit 1, nothing written."""


def _positive_float(text):
    try:
        value = float(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"not a number: {text!r}") from None
    if not math.isfinite(value) or value <= 0:
        raise argparse.ArgumentTypeError(f"must be a finite number above 0: {text!r}")
    return value


def parse(argv):
    ap = argparse.ArgumentParser(prog="evals/run.py", description="Run behaviour evals on a Herd version.")
    ap.add_argument("--list", action="store_true", help="list the evals and their cost estimate")
    ap.add_argument("--eval", dest="name", metavar="NAME")
    ap.add_argument("--herd-tag", metavar="X", help="a tag or commit of this repository")
    ap.add_argument("--runs", type=int, metavar="N")
    ap.add_argument("--replay", nargs="?", const="", default=None, metavar="PATH",
                    help="stored runs: a run_leg root or one run-N.jsonl; a replay eval with no PATH uses its fixture/")
    ap.add_argument("--model", default=DEFAULT_MODEL)
    ap.add_argument("--max-usd", type=_positive_float, default=1.0)
    ap.add_argument("--timeout", type=_positive_float, default=900.0, metavar="SECONDS", help="per leg")
    ap.add_argument("--root", metavar="DIR", help="the live run root; must not exist")
    ap.add_argument("--results", default=str(HERE / "results"), metavar="DIR")
    ap.add_argument("--evals", default=str(HERE), metavar="DIR", help="the eval folders (tests use a temp folder)")
    ap.add_argument("--python", metavar="DIR", help="a Python install to copy into each run (see run_leg.py)")
    ap.add_argument("--herd-models", metavar="MODEL",
                    help="set herd.toml [models] design and build to MODEL in each run, for a model that is not "
                         "Claude (docs/evals-open-models.md); the fixture's other herd.toml tables stay")
    ap.add_argument("--overwrite", action="store_true", help="replace an existing result file")
    ap.add_argument("--dry-run", action="store_true", help="print the commands; start nothing, write nothing")
    return ap.parse_args(argv)


def main(argv=None, env=None):
    """The exit code (see the module doc). argv defaults to the command line, env to the process environment."""
    argv = sys.argv[1:] if argv is None else argv
    env = dict(os.environ) if env is None else dict(env)
    try:
        ns = parse(argv)
    except SystemExit as e:  # argparse has printed its message
        return e.code if isinstance(e.code, int) else 0
    try:
        return dispatch(ns, env)
    except Refused as e:
        print(f"refused: {e}", file=sys.stderr)
        return 2
    except OSError as e:
        print(f"refused: {e}", file=sys.stderr)
        return 2
    except ScorerFault as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("interrupted: the live runs were killed", file=sys.stderr)
        return 130


def dispatch(ns, env):
    try:
        evals = registry.load_evals(ns.evals)
    except registry.RegistryError as e:
        raise Refused(str(e)) from None
    if ns.list:
        for ev in evals.values():
            print(f"{ev.name}  {ev.kind}  about {ev.cost_usd * ev.runs:.2f} USD ({ev.runs} runs)  {ev.description}")
        return 0
    ev = choose(evals, ns.name)
    if ns.replay is not None or ev.kind == "replay":  # a replay eval with no --replay replays its fixture/
        return replay(ev, ns, env)
    return live(ev, ns, env)


def choose(evals, name):
    known = ", ".join(evals) or "none"
    if not name:
        raise Refused(f"--eval NAME is needed; the evals are: {known}")
    if name not in evals:
        raise Refused(f"unknown eval {name!r}; the evals are: {known}")
    return evals[name]


# Versions and Herd tags

def check_version(version, where):
    if not VERSION.fullmatch(version) or ".." in version:
        raise Refused(f"{where} names version {version!r}, which is not a version (letters, digits, '.', '+', '-')")


def manifest_version(raw, where):
    """The version of a plugin.json given as bytes. Refused when it is unreadable or has no string version."""
    try:
        data = json.loads(raw)
    except ValueError:
        raise Refused(f"{where} is not readable JSON") from None
    version = data.get("version") if isinstance(data, dict) else None
    if not isinstance(version, str):
        raise Refused(f"{where} has no string version")
    check_version(version, where)
    return version


def stored_version(plugin):
    """The version a stored run's plugin folder names, or None when it has no plugin.json."""
    manifest = plugin / ".claude-plugin" / "plugin.json"
    if not manifest.exists():
        return None
    try:
        raw = manifest.read_bytes()
    except OSError as e:
        raise Refused(f"{manifest} cannot be read: {e.strerror}") from None
    return manifest_version(raw, str(manifest))


def git(*args):
    return subprocess.run(["git", "-C", str(ROOT), *args], capture_output=True, text=True, check=True).stdout.strip()


def tag_version(tag):
    """(commit sha, version) of a tag or commit of this repository. Refused when it is neither or has no plugin.json."""
    if tag.startswith("-") or not run_leg.tag_exists(tag):
        raise Refused(f"{tag} is not a tag or commit of this repository")
    sha = git("rev-parse", "--verify", "-q", f"{tag}^{{commit}}")
    for spec in (f"{tag}:plugin/.claude-plugin/plugin.json", f"{tag}:.claude-plugin/plugin.json"):
        shown = subprocess.run(["git", "-C", str(ROOT), "show", spec], capture_output=True)
        if shown.returncode == 0:
            return sha, manifest_version(shown.stdout, spec)
    raise Refused(f"{tag} has no readable plugin.json")


# Stored runs (replay)

def single_run(log):
    m = LOG_NAME.fullmatch(log.name)
    if not m:
        raise Refused(f"{log} is not a run-N.jsonl")
    work = log.parent / f"run-{m.group(1)}" / "work"
    if not work.is_dir():
        raise Refused(f"{log} has no {work.parent.name}/work folder")
    return [(int(m.group(1)), log, work)]


def root_runs(root):
    """[(number, log, work)] for every run in a run_leg root. Refused on a duplicate number or a half run."""
    spellings, logs, folders = {}, {}, {}
    for entry in sorted(root.iterdir()):
        m = RUN_NAME.fullmatch(entry.name)
        if m:
            num = int(m.group(1))
            spellings.setdefault(num, set()).add(m.group(1))
            (logs if m.group(2) else folders)[num] = entry
    for num, names in sorted(spellings.items()):
        if len(names) > 1:
            raise Refused(" and ".join(f"run-{n}" for n in sorted(names)) + f" both name run {num}")
    runs = []
    for num in sorted(spellings):
        if num not in logs:
            raise Refused(f"run-{num} has a folder but no run-{num}.jsonl")
        if num not in folders or not (folders[num] / "work").is_dir():
            raise Refused(f"run-{num}.jsonl has no run-{num}/work folder")
        runs.append((num, logs[num], folders[num] / "work"))
    if not runs:
        raise Refused(f"{root} holds no runs (run-N.jsonl with run-N/work)")
    return runs


def stored_runs(path):
    if path.is_file():
        return single_run(path)
    if not path.is_dir():
        raise Refused(f"--replay {path} is missing: it is a run_leg root or one run-N.jsonl")
    return root_runs(path)


def replay_version(found, tag):
    """(version, sha) of a replay: the runs' version, which --herd-tag must match when it is given."""
    stored = {stored_version(work.parent / "plugin") for _, _, work in found}
    if len(stored) > 1:
        raise Refused("the runs name different Herd versions: " + ", ".join(sorted(str(v) for v in stored)))
    stored = stored.pop()
    if not tag:
        if stored is None:
            raise Refused("no Herd version: the runs have no plugin.json and no --herd-tag was given")
        return stored, None
    sha, tag_v = tag_version(tag)
    if stored is not None and stored != tag_v:
        raise Refused(f"the runs are Herd {stored} but --herd-tag {tag} is Herd {tag_v}")
    return tag_v, sha


def replay(ev, ns, env):
    if ns.dry_run:
        raise Refused("--dry-run is for live runs: a replay starts nothing")
    if ns.runs is not None:
        raise Refused("--runs cannot be used with --replay: the stored runs are the runs")
    if ns.replay:
        path = Path(ns.replay)
    elif ev.kind == "replay":
        path = ev.fixture
    else:
        raise Refused(f"--replay needs a PATH for the scenario eval {ev.name}")
    found = stored_runs(path)
    version, sha = replay_version(found, ns.herd_tag)
    slot = result_path(ns.results, version, ev, "replay")
    check_result_slot(slot, ns.overwrite)
    runs = [Run(log, work) for _, log, work in found]
    for run in runs:
        if run.problem:
            raise Refused(f"{run.log} {run.problem}")
        if run.result is None:
            raise Refused(f"{run.log} has no result event: the run did not finish")
    rows = [leg_row(num, run, *score(ev, run), True) for (num, _, _), run in zip(found, runs)]
    model = next((r.model for r in runs if r.model), None)
    return emit(ev, "replay", version, sha, model, rows, slot, ns.overwrite)


# Live runs

def live_runs(ev, ns):
    """The number of runs. Refused when there is no tag, the runs are not one or more, or the cost is over the cap."""
    if not ns.herd_tag:
        raise Refused("a live run needs --herd-tag: a tag or commit of this repository")
    n = ns.runs if ns.runs is not None else ev.runs
    if n < 1:
        raise Refused(f"--runs must be at least 1, got {n}")
    cost = n * ev.cost_usd
    if cost > ns.max_usd:
        raise Refused(f"{ev.name} would cost about {cost:.2f} USD ({n} runs at {ev.cost_usd:.2f} each), "
                      f"over --max-usd {ns.max_usd:g}")
    return n


def read_prompt(ev):
    path = ev.fixture / "prompt.md"
    try:
        text = path.read_bytes().decode("utf-8")
    except OSError as e:
        raise Refused(f"{path} cannot be read: {e.strerror}") from None
    except ValueError:
        raise Refused(f"{path} is not UTF-8") from None
    if "\0" in text:
        raise Refused(f"{path} has a NUL byte")
    if not text.strip():
        raise Refused(f"{path} is empty")
    return text


def live_tools(ns, env):
    """Refused unless claude is on PATH and a Python of 3.11 or newer can run Herd in a run."""
    if shutil.which("claude", path=env.get("PATH", "")) is None:
        raise Refused("claude is not on PATH")
    if ns.python:
        if not os.path.isfile(os.path.join(ns.python, "bin", "python3")):
            raise Refused(f"--python {ns.python} has no bin/python3")
        return
    problem = run_leg.python_problem(env)
    if problem:
        raise Refused(f"Herd needs a python3 of 3.11 or newer that a run can reach: {problem}; "
                      "pass --python DIR to copy one into each run")


def with_models(text, model):
    """herd.toml text with its [models] table replaced by design and build = model; other tables are kept."""
    kept, skipping = [], False
    for line in text.splitlines():
        header = line.strip()
        if header.startswith("[") and not header.startswith("[["):
            skipping = header.split("#", 1)[0].strip() == "[models]"
        if not skipping:
            kept.append(line)
    rest = "\n".join(kept).strip()
    return f'[models]\ndesign = {json.dumps(model)}\nbuild = {json.dumps(model)}\n' + (f"\n{rest}\n" if rest else "")


def make_seed(name, repo, env, models=None):
    """run_leg's seed for the baseline commit: the tree of fixture/repo, read from a temporary git repository.
    With models, its herd.toml names that model for design and build (an open model, not a Claude tier)."""
    tmp = Path(tempfile.mkdtemp(prefix="herd-eval-seed-"))
    try:
        src = tmp / "src"
        if repo.is_dir():
            shutil.copytree(repo, src, ignore=shutil.ignore_patterns("__pycache__"))
        else:
            src.mkdir()
        if models:
            toml = src / "herd.toml"
            toml.write_text(with_models(toml.read_text() if toml.is_file() else "", models))
        genv = {**env, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}
        for args in (["init", "-q"], ["add", "-A", "-f"]):
            subprocess.run(["git", "-C", str(src), *args], check=True, capture_output=True, env=genv)
        tree = subprocess.run(["git", "-C", str(src), "write-tree"], check=True, capture_output=True, text=True,
                              env=genv).stdout.strip()
        gitdir = src / ".git"
        return {"id": name, "tree": tree, "paths": run_leg.tree_paths(gitdir, tree, name, genv),
                "pack": run_leg.build_pack(gitdir, tree, name, genv), "venv": None}
    except (subprocess.CalledProcessError, OSError, ValueError) as e:
        raise Refused(f"cannot seed {name} from {repo}: {e}") from None
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def leg_namespace(ev, ns, n):
    """run_leg's options for this eval: the budget per run is --max-usd split over the runs."""
    argv = ["--name", ev.name, "--runs", str(n), "--model", ns.model, "--prompt", "-", "--herd-tag", ns.herd_tag,
            "--budget", str(ns.max_usd / n)]
    if ns.python:
        argv += ["--python", ns.python]
    return run_leg.parse(argv)


def check_root(root, env):
    home = Path(os.path.realpath(env.get("HOME", os.path.expanduser("~"))))
    if root.is_relative_to(home):
        raise Refused(f"root {root} is inside HOME ({home}); a run could read it through ~")
    if root.exists():
        raise Refused(f"root {root} already exists")


def check_result_slot(slot, overwrite):
    """Refused unless the result file can be written, so a live run never spends and then loses its result."""
    if slot.is_dir():
        raise Refused(f"{slot} is a folder, not a result file")
    if slot.exists() and not overwrite:
        raise Refused(f"{slot} exists; pass --overwrite to replace it")
    top = next(p for p in slot.parents if p.exists())
    if not (top.is_dir() and os.access(top, os.W_OK | os.X_OK)):
        raise Refused(f"cannot write {slot}: {top} is not a writable folder")


def start_all(leg, prompt, run_dirs, root, env, procs):
    for i, run_dir in enumerate(run_dirs, 1):
        cmd = run_leg.build_command(leg, prompt, run_dir)
        procs.append(run_leg.start(cmd, run_dir, root / f"run-{i}.jsonl", root / f"run-{i}.err", env))


def wait_all(procs, timeout):
    """Wait for every run until one deadline. Returns the numbers of the runs still going at the deadline."""
    deadline = time.monotonic() + timeout
    late = set()
    for i, proc in enumerate(procs, 1):
        try:
            proc.wait(timeout=max(0.0, deadline - time.monotonic()))
        except subprocess.TimeoutExpired:
            late.add(i)
    return late


def kill_all(procs):
    """SIGKILL the process group of every run still going (each run starts its own session)."""
    for proc in procs:
        if proc.poll() is None:
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except OSError:
                pass
            proc.wait()


def live_row(ev, num, run, late, timeout):
    if late:
        return leg_row(num, run, False, f"timed out after {timeout:g} s and was killed", False)
    if run.problem:
        return leg_row(num, run, False, f"the log {run.problem}: the run did not finish cleanly", False)
    if run.result is None:
        return leg_row(num, run, False, "no result line in the log: the run did not finish", False)
    return leg_row(num, run, *score(ev, run), True)


def live(ev, ns, env):
    n = live_runs(ev, ns)
    prompt = read_prompt(ev)
    live_tools(ns, env)
    sha, version = tag_version(ns.herd_tag)
    slot = result_path(ns.results, version, ev, "live")
    check_result_slot(slot, ns.overwrite)
    leg = leg_namespace(ev, ns, n)
    repo = ev.fixture / "repo"
    if ns.herd_models is not None and (not ns.herd_models.strip() or "\n" in ns.herd_models):
        raise Refused("--herd-models needs one model name, such as qwen4")
    seed = make_seed(ev.name, repo, env, ns.herd_models) if repo.is_dir() or ns.herd_models else None
    root = Path(os.path.realpath(ns.root)) if ns.root else None
    if root is not None:
        check_root(root, env)
    if ns.dry_run:
        return dry_run(leg, prompt, root or Path("<new temp folder>") / "runs", n)
    if ev.live_env is None:
        return launch_in_root(ev, ns, env, leg, prompt, root, seed, (version, sha), slot, n)
    tmp = Path(tempfile.mkdtemp(prefix="herd-eval-env-"))  # removed after the runs; a refusal leaves no root
    try:
        try:
            env = ev.live_env(env, tmp)
        except (ValueError, OSError) as e:
            raise Refused(f"{ev.name}: {e}") from None
        return launch_in_root(ev, ns, env, leg, prompt, root, seed, (version, sha), slot, n)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def launch_in_root(ev, ns, env, leg, prompt, root, seed, version_sha, slot, n):
    if root is None:
        root = Path(tempfile.mkdtemp(prefix="herd-eval-")) / "runs"
        check_root(root, env)
    return launch(ev, ns, env, leg, prompt, root, seed, version_sha, slot, n)


def dry_run(leg, prompt, root, n):
    for i in range(1, n + 1):
        run_dir = root / f"run-{i}"
        print(f"run-{i}: cd {run_dir / 'work'} && {shlex.join(run_leg.build_command(leg, prompt, run_dir))}")
    print("dry run: nothing started")
    return 0


def _interrupt(number, frame):
    """A killed or hung-up runner stops its runs, the same way as Ctrl-C: they would spend with no deadline."""
    raise KeyboardInterrupt


def launch(ev, ns, env, leg, prompt, root, seed, version_sha, slot, n):
    version, sha = version_sha
    try:
        run_dirs = [run_leg.create_run(root, n, i, leg, env, seed) for i in range(1, n + 1)]
    except (ValueError, OSError) as e:
        shutil.rmtree(root, ignore_errors=True)
        raise Refused(str(e)) from None
    print(f"root: {root}", flush=True)
    leg_env = {k: v for k, v in env.items() if k not in run_leg.SWITCH_KEYS}
    procs = []
    previous = {s: signal.signal(s, _interrupt) for s in (signal.SIGTERM, signal.SIGHUP)}
    try:
        start_all(leg, prompt, run_dirs, root, leg_env, procs)
        late = wait_all(procs, ns.timeout)
    finally:
        kill_all(procs)
        for number, handler in previous.items():
            signal.signal(number, handler)
    rows = [live_row(ev, i, Run(root / f"run-{i}.jsonl", d / "work"), i in late, ns.timeout)
            for i, d in enumerate(run_dirs, 1)]
    return emit(ev, "live", version, sha, ns.model, rows, slot, ns.overwrite)


# Scoring and results

def score(ev, run):
    """(passed, detail) from the eval's scorer. ScorerFault when it raises or returns anything but (bool, str)."""
    try:
        out = ev.score(run)
    except Exception as e:  # a scorer may fail in any way: the runner reports it, it does not hide it
        raise ScorerFault(f"the scorer of {ev.name} raised {type(e).__name__}: {e}") from None
    if not (isinstance(out, tuple) and len(out) == 2 and isinstance(out[0], bool) and isinstance(out[1], str)):
        raise ScorerFault(f"the scorer of {ev.name} must return (bool, str), got {str(out)[:80]!r}")
    return out


def leg_row(num, run, passed, detail, finished):
    return {"run": num, "passed": passed, "detail": detail, "finished": finished, "cost_usd": run.cost_usd,
            "subtype": (run.result or {}).get("subtype")}


def result_path(results, version, ev, mode):
    suffix = ".replay.json" if mode == "replay" else ".json"
    return Path(os.path.realpath(results)) / version / f"{ev.name}{suffix}"


def write_result(slot, text, overwrite):
    """The file written. Without overwrite, a result that appeared during the runs is kept and this one goes beside it."""
    slot.parent.mkdir(parents=True, exist_ok=True)
    tmp = slot.with_name(f".{slot.name}.{os.getpid()}.tmp")
    tmp.write_text(text, encoding="utf-8")
    if overwrite:
        os.replace(tmp, slot)
        return slot
    target = slot
    try:
        os.link(tmp, target)  # fails when the target exists, unlike a rename
    except FileExistsError:
        target = slot.with_name(f"{slot.stem}.{os.getpid()}.json")
        os.link(tmp, target)
        print(f"warning: {slot} appeared during the runs; kept it and wrote {target}", file=sys.stderr)
    tmp.unlink()
    return target


def emit(ev, mode, version, sha, model, rows, slot, overwrite):
    passed = sum(1 for r in rows if r["passed"])
    record = {"eval": ev.name, "kind": ev.kind, "mode": mode, "herd_version": version, "herd_ref": sha,
              "model": model, "passed": passed, "total": len(rows), "pass_rate": passed / len(rows),
              "cost_usd": sum(r["cost_usd"] for r in rows), "runs": rows}
    slot = write_result(slot, json.dumps(record, indent=2) + "\n", overwrite)
    for r in rows:
        print(f"run-{r['run']}: {'pass' if r['passed'] else 'fail'}  {r['detail']}")
    print(f"{ev.name}: {passed}/{len(rows)} passed")
    print(f"result: {slot}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
