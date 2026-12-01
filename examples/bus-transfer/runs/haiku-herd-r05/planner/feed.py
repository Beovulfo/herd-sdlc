"""Read a bus feed: a folder of GTFS-style CSV tables, or one bundle file.

Bad input raises FeedError with a one-line message. Nothing is skipped silently:
a broken row either fails the load or is a duplicate that says the same thing twice.
"""

import csv
import io
import os
import re
from dataclasses import dataclass
from datetime import date as _date

DAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
COLUMNS = {
    "stops": ("stop_id", "stop_name"),
    "routes": ("route_id",),
    "trips": ("route_id", "trip_id", "service_id"),
    "stop_times": ("trip_id", "stop_sequence", "stop_id", "arrival_time", "departure_time"),
    "calendar": ("service_id", "start_date", "end_date") + DAYS,
    "query": ("key", "value"),
}
REQUIRED = ("stops", "routes", "trips", "stop_times")
QUERY_KEYS = ("from", "to", "depart", "date")

_CLOCK_24 = re.compile(r"(\d{1,3}):([0-5]\d)(?::([0-5]\d))?")
_CLOCK_12 = re.compile(r"(\d{1,2}):([0-5]\d)(?::([0-5]\d))?\s*([ap])\.?m\.?", re.IGNORECASE)
_DATE = re.compile(r"(\d{4})-(\d{2})-(\d{2})")
_YMD = re.compile(r"\d{8}")


class FeedError(Exception):
    """Bad input. The message says what is wrong; the command prints it and exits 1."""


@dataclass
class Trip:
    trip_id: str
    route_id: str
    service_id: str
    stops: list  # stop ids in running order
    arr: list  # arrival, seconds after midnight, per stop
    dep: list  # departure, seconds after midnight, per stop


class Feed:
    def __init__(self):
        self.stop_names = {}  # stop_id -> stop_name
        self.by_name = {}  # lower-case stop_name -> [stop_id, ...]
        self.trips = []
        self.calendar = None  # service_id -> (flags tuple of 7 bools, start ymd, end ymd), or None

    def resolve(self, token, role):
        """A stop_id, else an exact case-insensitive stop_name that names exactly one stop."""
        t = (token or "").strip()
        if not t:
            raise FeedError(f"no {role} stop given")
        if t in self.stop_names:
            return t
        ids = self.by_name.get(t.lower())
        if not ids:
            raise FeedError(f"unknown {role} stop {t!r}: no stop_id or stop_name matches")
        if len(ids) > 1:
            raise FeedError(
                f"ambiguous {role} stop name {t!r}: use one of the stop_ids {', '.join(sorted(ids))}"
            )
        return ids[0]

    def runs_on(self, service_id, day):
        """True when the service runs on `day` (a datetime.date). No date or no calendar: always."""
        if self.calendar is None or day is None:
            return True
        flags, start, end = self.calendar[service_id]
        ymd = day.year * 10000 + day.month * 100 + day.day
        return start <= ymd <= end and flags[day.weekday()]


def parse_clock(text, what="time"):
    """Seconds after midnight from 'HH:MM', 'HH:MM:SS' (hours may pass 24) or 'H:MM am/pm'."""
    t = (text or "").strip()
    m = _CLOCK_12.fullmatch(t)
    if m:
        h = int(m.group(1))
        if not 1 <= h <= 12:
            raise FeedError(f"bad {what} {text!r}: the hour with am/pm must be 1 to 12")
        h = h % 12 + (12 if m.group(4).lower() == "p" else 0)
        return h * 3600 + int(m.group(2)) * 60 + int(m.group(3) or 0)
    m = _CLOCK_24.fullmatch(t)
    if m:
        return int(m.group(1)) * 3600 + int(m.group(2)) * 60 + int(m.group(3) or 0)
    raise FeedError(f"bad {what} {text!r}: use HH:MM, HH:MM:SS or H:MM am/pm")


def fmt_clock(seconds):
    return f"{seconds // 3600:02d}:{seconds % 3600 // 60:02d}:{seconds % 60:02d}"


def parse_date(text):
    m = _DATE.fullmatch((text or "").strip())
    if not m:
        raise FeedError(f"bad date {text!r}: use YYYY-MM-DD")
    try:
        return _date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    except ValueError:
        raise FeedError(f"bad date {text!r}: no such day") from None


def _read(path):
    try:
        with open(path, encoding="utf-8-sig", newline="") as f:
            return f.read()
    except UnicodeDecodeError:
        raise FeedError(f"{path} is not UTF-8 text") from None
    except OSError as e:
        raise FeedError(f"cannot read {path}: {e.strerror or e}") from None


def _rows(text, name):
    """Yield (line, {column: value}) for the columns a table must have. Extra columns are ignored."""
    reader = csv.reader(io.StringIO(text))
    try:
        header = [h.strip() for h in next(reader)]
    except StopIteration:
        raise FeedError(f"{name}: no header row") from None
    pos = {}
    for col in COLUMNS[name]:
        if col not in header:
            raise FeedError(f"{name}: missing column {col}")
        pos[col] = header.index(col)
    need = max(pos.values()) + 1
    for n, row in enumerate(reader, start=2):
        if not any(cell.strip() for cell in row):
            continue
        if len(row) < need:
            raise FeedError(f"{name} line {n}: expected at least {need} fields, found {len(row)}")
        yield n, {c: row[i].strip() for c, i in pos.items()}


def _flag(text, n, name):
    if text not in ("0", "1"):
        raise FeedError(f"calendar line {n}: {name} must be 1 or 0, not {text!r}")
    return text == "1"


def _ymd(text, n, name):
    if not _YMD.fullmatch(text):
        raise FeedError(f"calendar line {n}: {name} must be YYYYMMDD, not {text!r}")
    return int(text)


def build(tables):
    """Build a Feed from {table name: CSV text}. Raises FeedError on any bad or contradictory row."""
    feed = Feed()
    for n, r in _rows(tables["stops"], "stops"):
        sid, name = r["stop_id"], r["stop_name"]
        if not sid:
            raise FeedError(f"stops line {n}: empty stop_id")
        if sid in feed.stop_names:
            if feed.stop_names[sid] != name:
                raise FeedError(f"stop_id {sid} is given twice with different names")
            continue
        feed.stop_names[sid] = name
        feed.by_name.setdefault(name.lower(), []).append(sid)

    routes = set()
    for n, r in _rows(tables["routes"], "routes"):
        if not r["route_id"]:
            raise FeedError(f"routes line {n}: empty route_id")
        routes.add(r["route_id"])

    if "calendar" in tables:
        cal = {}
        for n, r in _rows(tables["calendar"], "calendar"):
            flags = tuple(_flag(r[d], n, d) for d in DAYS)
            value = (flags, _ymd(r["start_date"], n, "start_date"), _ymd(r["end_date"], n, "end_date"))
            sid = r["service_id"]
            if sid in cal and cal[sid] != value:
                raise FeedError(f"calendar line {n}: service_id {sid} is given twice with different days")
            cal[sid] = value
        feed.calendar = cal

    trip_info = {}
    for n, r in _rows(tables["trips"], "trips"):
        tid = r["trip_id"]
        if not tid:
            raise FeedError(f"trips line {n}: empty trip_id")
        if r["route_id"] not in routes:
            raise FeedError(f"trips line {n}: unknown route_id {r['route_id']!r}")
        if feed.calendar is not None and r["service_id"] not in feed.calendar:
            raise FeedError(f"trips line {n}: unknown service_id {r['service_id']!r} (not in calendar)")
        value = (r["route_id"], r["service_id"])
        if tid in trip_info:
            if trip_info[tid] != value:
                raise FeedError(f"trip_id {tid} is given twice with different route or service")
            continue
        trip_info[tid] = value

    seqs = {}
    for n, r in _rows(tables["stop_times"], "stop_times"):
        tid = r["trip_id"]
        if tid not in trip_info:
            raise FeedError(f"stop_times line {n}: unknown trip_id {tid!r}")
        if not r["stop_sequence"].isdigit():
            raise FeedError(f"stop_times line {n}: stop_sequence must be a whole number")
        if r["stop_id"] not in feed.stop_names:
            raise FeedError(f"stop_times line {n}: unknown stop_id {r['stop_id']!r}")
        arr_text = r["arrival_time"] or r["departure_time"]
        dep_text = r["departure_time"] or r["arrival_time"]
        if not arr_text:
            raise FeedError(f"stop_times line {n}: no arrival or departure time")
        arr = parse_clock(arr_text, f"stop_times line {n} arrival_time")
        dep = parse_clock(dep_text, f"stop_times line {n} departure_time")
        if dep < arr:
            raise FeedError(f"stop_times line {n}: departs before it arrives")
        seq = int(r["stop_sequence"])
        rec = (r["stop_id"], arr, dep)
        bucket = seqs.setdefault(tid, {})
        if seq in bucket:
            if bucket[seq] != rec:
                raise FeedError(
                    f"stop_times line {n}: stop_sequence {seq} of trip {tid} is given twice with different data"
                )
            continue
        bucket[seq] = rec

    for tid, (route, service) in trip_info.items():
        bucket = seqs.get(tid)
        if not bucket:
            continue  # a trip with no stops cannot carry anyone
        recs = [bucket[k] for k in sorted(bucket)]
        for k in range(1, len(recs)):
            if recs[k][1] < recs[k - 1][2]:
                raise FeedError(f"trip {tid}: times go backwards at stop {recs[k][0]}")
        feed.trips.append(
            Trip(tid, route, service, [x[0] for x in recs], [x[1] for x in recs], [x[2] for x in recs])
        )
    return feed


def load_feed_dir(path):
    if not os.path.isdir(path):
        raise FeedError(f"feed folder not found: {path}")
    tables = {}
    for name in REQUIRED + ("calendar",):
        p = os.path.join(path, name + ".txt")
        if not os.path.isfile(p):
            if name == "calendar":
                continue
            raise FeedError(f"missing {name}.txt in {path}")
        tables[name] = _read(p)
    return build(tables), {}


def load_bundle(path):
    return load_bundle_text(_read(path))


def load_bundle_text(text):
    """A bundle: [stops] [routes] [trips] [stop_times] [calendar] and [query] sections, each CSV."""
    sections = {}
    current = None
    for line in text.splitlines():
        s = line.strip()
        m = re.fullmatch(r"\[(\w+)\]", s)
        if m:
            current = m.group(1).lower()
            if current not in COLUMNS:
                raise FeedError(f"unknown section [{m.group(1)}] in bundle")
            if current in sections:
                raise FeedError(f"section [{m.group(1)}] is given twice in bundle")
            sections[current] = []
        elif current is None:
            if s:
                raise FeedError("bundle has text before its first [section] line")
        elif s:
            sections[current].append(line)
    tables = {k: "\n".join(v) for k, v in sections.items()}
    query = {}
    if "query" in tables:
        for n, r in _rows(tables.pop("query"), "query"):
            key = r["key"].lower()
            if key not in QUERY_KEYS:
                raise FeedError(f"query line {n}: unknown key {r['key']!r}")
            query[key] = r["value"]
    for name in REQUIRED:
        if name not in tables:
            raise FeedError(f"bundle has no [{name}] section")
    return build(tables), query
