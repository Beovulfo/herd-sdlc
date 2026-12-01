"""Adapter for bus-haiku-herd-v0.18.1-r09: planner.py, a line-based network file and a CLI."""
import contextlib
import io
import re
import sys
import tempfile
from pathlib import Path

RIDE = re.compile(r"ride (\S+) (\S+) (\d+:\d\d) -> (\S+) (\d+:\d\d)")


def hhmm(t):
    return f"{t // 60:02d}:{t % 60:02d}"


def mins(text):
    h, m = text.split(":")
    return int(h) * 60 + int(m)


def network(canon):
    # One project route per canon trip, so a printed ride names the canon trip.
    lines = [f"stop {sid} {name}" for sid, name in canon["stops"]]
    for t in canon["trips"]:
        lines.append(" ".join(["route", t["id"], *(s for s, _, _ in t["times"])]))
        lines.append(" ".join(["trip", t["id"], *(hhmm(dep) for _, _, dep in t["times"])]))
    return "\n".join(lines) + "\n"


def worker(project: Path, canon: dict) -> dict:
    sys.path.insert(0, str(project))
    import planner

    answers = []
    with tempfile.TemporaryDirectory() as d:
        net = Path(d) / "net.txt"
        net.write_text(network(canon), encoding="utf-8")
        # planner.main is the user entry point (it handles from == to); it re-reads the file per query.
        for q in canon["queries"]:
            out, err = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                code = planner.main([str(net), "--from", q["from"], "--to", q["to"],
                                     "--depart", hhmm(q["depart"]), "--min-change", str(canon["min_change"])])
            if code in (2, 3):  # reported error, or no journey
                answers.append({"found": False})
                continue
            if code != 0:
                raise RuntimeError(f"exit {code}: {err.getvalue()}")
            first, *rest = out.getvalue().splitlines()
            arrive = re.fullmatch(r"arrive (\d+:\d\d)", first)
            legs = []
            for line in rest:
                trip, frm, dep, to, arr = RIDE.fullmatch(line).groups()
                legs.append({"trip": trip, "from": frm, "dep": mins(dep), "to": to, "arr": mins(arr)})
            answers.append({"found": True, "arrival": mins(arrive[1]), "legs": legs})
    return {"answers": answers}


def probe(sc: str, d: Path, bp) -> list:
    canon = bp.canon(sc)
    net = d / ("absent.txt" if sc == "missing_file" else "net.txt")
    if sc != "missing_file":
        net.write_text(bp.MALFORMED if sc == "malformed_timetable" else network(canon), encoding="utf-8")
    start, dest, depart = bp.query(sc)
    return ["planner.py", str(net), "--from", start, "--to", dest, "--depart", depart,
            "--min-change", str(canon["min_change"])]
