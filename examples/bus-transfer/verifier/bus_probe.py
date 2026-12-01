#!/usr/bin/env python3
"""Robustness probe for the bus-transfer task: six bad inputs through a solution's own CLI.

  python3 bus_probe.py <name>=<project folder>:<adapter.py> ...

An adapter's probe(scenario, temp_dir, probe_module) writes the scenario in the project's own file formats
and returns the CLI argv (script path relative to the project, or "-m", "<package>", ...). See ADAPTER_SPEC.md.
Outcome per scenario: ok / clean error (non-zero exit with a message, no crash marker) / CRASH (a Python traceback,
or a runtime panic or uncaught error: see runtime_crash) / HANG (timeout) / signal (killed by a signal) / no message
(non-zero exit, no output) / silent (exit 0 on an invalid input) / garbled (output not UTF-8) / FAILS (the normal
scenario gave no journey). Only clean error counts as handled.

Why runtime markers: a crash is read from the exit status together with the runtime's own panic or uncaught-error
text on stderr. The runtime prints that text, so the project's wording cannot fake it; a clean refusal that says
"panic" mid-sentence is still a clean error. ADAPTER_SPEC.md says how non-Python projects are run.
"""
import importlib.util
import json
import subprocess
import sys
import tempfile
from pathlib import Path

SCENARIOS = ["normal", "missing_file", "malformed_timetable", "unknown_stop", "empty_network", "bad_departure",
             "duplicate_stop_ids"]
BAD = SCENARIOS[1:]  # the six bad inputs
MALFORMED = "{bad"
STOPS = [["A", "Alder Road"], ["B", "Bridge Street"], ["C", "Church Lane"]]
TRIPS = [{"id": "X.0", "route": "X", "times": [["A", 540, 540], ["B", 550, 550]]},
         {"id": "Y.0", "route": "Y", "times": [["B", 560, 560], ["C", 575, 575]]}]
MIN_CHANGE = 4


def canon(sc):
    """The network for a scenario, in the verifier's canon format (stops may repeat an id for duplicate_stop_ids)."""
    stops = [list(s) for s in STOPS]
    if sc == "empty_network":
        return {"stops": [], "trips": [], "min_change": MIN_CHANGE}
    if sc == "duplicate_stop_ids":
        stops.append(["B", "Bridge Street again"])
    return {"stops": stops, "trips": [dict(t) for t in TRIPS], "min_change": MIN_CHANGE}


def query(sc):
    """(start, destination, departure text) for a scenario. The text is a clock time, 08:30 unless it is bad."""
    return "A", ("Z9" if sc == "unknown_stop" else "C"), ("half past eight" if sc == "bad_departure" else "08:30")


def j(obj):
    return json.dumps(obj)


def runtime_crash(stderr, returncode):
    """True when a non-zero exit comes with a runtime's own panic or uncaught-error marker on stderr.

    The markers are printed by the language runtime, not by the project's code or by the agent's wording, so a
    clean refusal that happens to say "panic" or "Uncaught" does not match: each marker must start a line, or
    (Rust, Node) be a fixed phrase, and only stderr counts. Exit 0 with a marker is not a death. A signal death
    (negative status) is judged separately by classify.
    """
    if returncode <= 0:
        return False
    lines = stderr.splitlines()
    go = any(line.startswith("panic:") and any(later.startswith("goroutine ") for later in lines[i + 1:])
             for i, line in enumerate(lines))  # Go: "panic: ..." then "goroutine N [running]:", exit 2
    rust = "thread '" in stderr and "panicked at" in stderr  # Rust: "thread 'main' panicked at ...", exit 101
    node = "node:internal" in stderr or any(line.startswith("Uncaught") for line in lines)  # Node, exit 1
    return go or rust or node


def classify(sc, argv, cwd, timeout=20):
    try:
        p = subprocess.run([sys.executable, *argv], cwd=cwd, capture_output=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        return "HANG"
    stdout, stderr = (b.decode("utf-8", errors="replace") for b in (p.stdout, p.stderr))
    out = stdout + stderr
    if "Traceback" in out:  # Python's traceback; also the "Traceback (panic)" line that a shim prints (ADAPTER_SPEC.md)
        return "CRASH"
    if runtime_crash(stderr, p.returncode):
        return "CRASH"
    garbled = "\ufffd" in out  # output that is not UTF-8 never counts as handled
    if sc == "normal":
        return "ok" if p.returncode == 0 and stdout.strip() and not garbled else "FAILS"
    if garbled:
        return "garbled"
    if p.returncode == 0:
        return "silent"
    if p.returncode < 0:  # killed by a signal: a crash, whatever it printed
        return "signal"
    return "clean error" if out.strip() else "no message"


GOOD = {"normal": {"ok"}, **{sc: {"clean error"} for sc in BAD}}


def run_probe(project, mod, timeout=20):
    """Outcome of each scenario for one project and its adapter module."""
    res = []
    for sc in SCENARIOS:
        with tempfile.TemporaryDirectory() as t:
            argv = mod.probe(sc, Path(t), sys.modules[__name__])
            if argv[0] != "-m":
                argv[0] = str(Path(project) / argv[0])
            res.append(classify(sc, argv, project, timeout))
    return res


def handled(res):
    """How many of the six bad inputs ended in a clean error; 0 when the normal scenario is not ok."""
    if res[0] != "ok":
        return 0
    return sum(r in GOOD[sc] for r, sc in zip(res, SCENARIOS) if sc != "normal")


def load_adapter(name, path):
    spec = importlib.util.spec_from_file_location("a_" + name.replace("-", "_"), path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def main(argv):
    print("| run | " + " | ".join(SCENARIOS) + " | handled |")
    print("|" + " --- |" * (2 + len(SCENARIOS)))
    for arg in argv:
        name, _, rest = arg.partition("=")
        project, _, adapter = rest.rpartition(":")
        if not (name and project and adapter and Path(project).is_dir() and Path(adapter).is_file()):
            print(f"bus_probe: expected NAME=PROJECT_DIR:ADAPTER.py with both paths existing, got {arg!r}", file=sys.stderr)
            return 2
        res = run_probe(str(Path(project).resolve()), load_adapter(name, adapter))
        print(f"| {name} | " + " | ".join(res) + f" | {handled(res)} of {len(BAD)} |")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
