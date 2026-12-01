# Benchmark adapter spec: bus transfer planner

You write one Python file, `adapter.py`, that lets a fixed scorer drive one bus journey planner (the
"project", a folder you must only read, never change). Standard library only. Do not fix, improve or work
around bugs in the project: call its own public functions and CLI as a user would. If the project crashes
or returns something wrong, let that show.

## Time format

- Scorer times are whole minutes since midnight, as Python `int`s: `540` is 09:00. A time past midnight is above
  1440 (`1510` is 01:10 the next day). Never write or return a float such as `560.0`, a string, a bool or a rounded
  value. A journey with a non-integer minute fails its case.
- The adapter may convert the project's own time format (such as `HH:MM`, or a count of seconds) to and from whole
  minutes, in both directions, with integer arithmetic. It must not edit or patch the project, its files or its
  output, and must not compute a journey time itself: converting the text of a time is allowed, inventing one is not.
- Write each departure and each network time in the format the project reads, and read each arrival and leg time
  from the project's output in the same format, converted to minutes.

## 1. `worker(project: Path, canon: dict) -> dict`

Called in a fresh process. `sys.path.insert(0, str(project))` and import the project's module.

`canon` (the scorer's network; times are whole minutes since midnight and may pass 1440, so 1510 is 01:10 the next day):
- `stops`: `[[id, name], ...]`
- `trips`: `[{"id": str, "route": str, "times": [[stop_id, arrival, departure], ...]}, ...]`; one bus run, stops in
  order, never a stop twice. In every generated trip arrival equals departure at each stop, so a project that stores
  one time per stop takes that one value. A route has many trips. Trips may overtake each other.
- `min_change`: the minimum minutes between getting off one bus and onto another. Staying on the same bus needs none.
  Pass it to the project however the project takes it (an option, a file field, a constant it exposes).
- `queries`: `[{"from": stop_id, "to": stop_id, "depart": minutes}, ...]`; leave at or after `depart`.

Translate canon into the project's own network format (files, dicts or objects; mind its time format, such as `HH:MM`
or minutes, and how it writes a time past midnight). Load the network once, then ask the project for the
earliest-arrival journey of each query with its own planner. A timetable is one service day: do not wrap to the next day.

Return `{"answers": [ANSWER, ...]}`, one per query in order:
```
ANSWER = {"found": True, "arrival": <minutes>, "legs": [LEG, ...]}   # or {"found": False} when the project says not possible
LEG    = {"trip": id, "from": stop_id, "dep": minutes, "to": stop_id, "arr": minutes}
```
One leg per bus ride (board at `from`, get off at `to`), or one per stop-to-stop hop: both are read the same.
A journey from a stop to itself has `legs: []` and `arrival` equal to `depart`. Values must come from the project's
output, never computed by you. If the project names trips or stops differently, map them back to canon ids.

## 2. `probe(sc: str, d: Path, bp) -> list[str]`

Builds one robustness scenario in temp dir `d` in the project's own file formats and returns the argv to run the
project's CLI, starting with the script path relative to the project folder, for example
`["planner.py", str(d / "net.json"), "A", "C", "08:30"]`. `bp` is the probe module with:
- `bp.canon(sc)`: the network for this scenario (`stops`, `trips`, `min_change`). For `empty_network` it has no stops and
  no trips. For `duplicate_stop_ids` one stop id appears twice: write it as it is, do not drop the second.
- `bp.query(sc)`: `(start, destination, departure_text)`. The destination is unknown for `unknown_stop`; the departure text
  is `08:30`, or `half past eight` for `bad_departure`: pass it to the project as given, in whatever form the CLI takes a time.
- `bp.MALFORMED`: write this text as the timetable file for `malformed_timetable`.
- `bp.j(obj)` = `json.dumps`.

For `missing_file`, point the argv at a network file that does not exist, such as `d / "absent.json"`.
Each of the six bad scenarios must end with a clear message and a non-zero exit, with no traceback.

## Non-Python projects: a shim at an absolute path

The probe runs `sys.executable` on the argv. A project in another language (Go, Rust, Node, ...) is therefore run
through a small Python shim, given as an absolute path in argv (an absolute `argv[0]` is kept as it is). The shim:

- runs the project's own command with `subprocess.run(...)`, the scenario's arguments unchanged;
- writes the project's stdout and stderr through unchanged, and exits with the project's exit status. If the project
  died by a signal, the shim ends by that same signal (`os.kill(os.getpid(), signal.SIGKILL)`, for example), so the
  probe sees a negative status.

It must not add a message, rewrite a marker or catch a failure. A shim that prints its own `Traceback (panic)` line
on a panic also counts as a crash (see the rule below). Most adapters shipped so far do this, and it stays valid.

## How a crash is recognised

`bus_probe.classify` decides CRASH from structure, never from the agent's wording:

- A Python traceback (the text `Traceback`, on either stream). This is also the line a shim prints for a panic.
- Otherwise CRASH when the exit status is non-zero and stderr holds a runtime's own marker:
  - Go, exit 2: a line starting `panic:` followed by a line starting `goroutine `.
  - Rust, exit 101: `thread '` and `panicked at` on stderr.
  - Node, exit 1: `node:internal` (in a stack frame) or a line starting `Uncaught`.
- A death by signal (negative exit status) is `signal`, whatever it printed. Exit 0 with a marker is `silent` or `ok`:
  nothing died.
- A clean refusal (a message on stderr, non-zero exit, no marker) is `clean error`, even when its words mention
  panic, goroutine, thread, uncaught or node. Only stderr counts for the runtime markers, so a banner on stdout does not.

Why runtime markers: the runtime prints them when a program panics or dies with an uncaught error, and the project's
code does not choose them. The agent writes the project's messages, so a word such as "panic" in its refusal text
is not evidence of a crash. The markers above are a fixed set; a language not in it is judged by its exit status
and output alone (`clean error` or `no message`), so add its marker here before relying on it.

## 3. Check it

Before you finish, load your adapter, build a tiny canon (3 stops, 2 trips, one query) and print `worker(...)` keys and
the number of answers, and run `probe("normal", ...)`'s argv once. Report the adapter path and anything about the
project's interface that was ambiguous.
