"""Independent review receipts. A tool launch alone never proves completion."""
import hashlib
import json
import os
import re
import tempfile
from pathlib import Path


def snapshot(task):
    """Bind the verdict to the original checks, allowing additional checks for findings."""
    criteria = task["criteria"]
    result = {}
    for c in criteria:
        cid = c["id"]
        if not isinstance(cid, str) or not cid or cid in result:
            raise ValueError("invalid review criterion")
        payload = json.dumps([c["text"], c["source"], c.get("check", "")], sort_keys=True)
        result[cid] = hashlib.sha256(payload.encode()).hexdigest()
    if not result:
        raise ValueError("no criteria")
    return result


def valid(verdict, original):
    def text(s):
        return isinstance(s, str) and 0 < len(s.strip()) <= 2000

    if not isinstance(verdict, dict) or not text(verdict.get("summary")):
        return False
    gaps = verdict.get("findings")
    return isinstance(gaps, list) and len(gaps) <= 2 and all(
        isinstance(g, dict) and text(g.get("criterion")) and g["criterion"] in original
        and text(g.get("gap")) and f"R{i}" not in original for i, g in enumerate(gaps, 1))


def details(record, task):
    """Report lifecycle and applicability separately, including changes while a reviewer was running."""
    result = {"status": status(record, task), "completed": False}
    if result["status"] in ("missing", "invalid"):
        return result
    result["stopped"] = bool(record.get("stopped"))
    if record.get("host") in ("claude", "codex"):
        result["host"] = record["host"]
    for key in ("after_red", "changed_at_stop", "model_matches"):
        if isinstance(record.get(key), bool):
            result[key] = record[key]
    if record.get("reason") in ("missing-model", "invalid-verdict", "empty-transcript", "unstructured"):
        result["reason"] = record["reason"]
    if "verdict" in record:
        result.update(completed=True, findings=[g["criterion"] for g in record["verdict"]["findings"]])
    return result


def status(record, task):
    if record is None:
        return "missing"
    try:
        original = record["criteria"]
        current = snapshot(task)
        if not isinstance(original, dict) or not original or not record["agent_id"]:
            return "invalid"
        stale = record.get("changed_at_stop") or any(current.get(k) != v for k, v in original.items())
        if "verdict" not in record:
            if record.get("stopped"):
                return "unverified"
            return "stale" if original != current else "pending"
        if record["model"] and record["completed"] and valid(record["verdict"], original):
            return "stale" if stale else "completed"
    except (KeyError, TypeError, ValueError, AttributeError, RecursionError):
        pass
    return "invalid"


def save(path, record):
    with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, delete=False) as f:
        json.dump(record, f, indent=2)
    os.replace(f.name, path)


def apply_event(h, root, slug, event):
    """Apply a normalized review under the caller's ownership check and lifecycle lock."""
    path = h._dir(root, slug) / "review.json"
    task = h.load_task(root, slug)
    record = h._state(path, {})
    identity = {k: event[k] for k in ("host", "session", "agent_id")}
    if event["phase"] == "start":
        if record.get("verdict", {}).get("findings"):  # retries cannot erase obligations
            return
        save(path, dict(identity, started=h.now(), criteria=snapshot(task),
                        after_red=(path.parent / "red.json").is_file()))
        return
    if event["phase"] != "stop" or record.get("stopped") or "verdict" in record:
        return
    if any(record.get(k, "claude" if k == "host" else None) != value for k, value in identity.items()):
        return
    record.update(stopped=h.now(), changed_at_stop=snapshot(task) != record["criteria"])
    model, message = event.get("model"), event.get("message")
    raw = message.strip() if isinstance(message, str) else ""
    verdict = parse_verdict(raw)
    if not isinstance(model, str) or not model.strip():
        record["reason"] = "missing-model"
    elif valid(verdict, record["criteria"]):
        record.update(model=model, completed=record["stopped"], verdict=verdict)
        requested = (h.task_models(root, slug) or {}).get("review")
        if requested:
            record.update(requested_model=requested, model_matches=h.model_matches(requested, model))
    else:
        record["reason"] = "empty-transcript" if not raw else "unstructured" if verdict is None else "invalid-verdict"
    save(path, record)


def parse_verdict(raw):
    """Read explicit reviewer handback lines, or the original JSON protocol. Never infer approval from prose."""
    lines = [line.strip() for line in raw.splitlines() if line.strip().startswith("REVIEW ")]
    if lines:
        if len(lines) == 1 and lines[0].startswith("REVIEW CLEAR "):
            return dict(summary=lines[0][len("REVIEW CLEAR "):].strip(), findings=[])
        findings = []
        for line in lines:
            match = re.fullmatch(r"REVIEW GAP (\S+) (.+)", line)
            if not match:
                return None
            findings.append(dict(criterion=match[1], gap=match[2]))
        return dict(summary="Supported gaps", findings=findings)
    fenced = re.fullmatch(r"```(?:json)?\s*(.*?)\s*```", raw, re.DOTALL)
    try:
        return json.loads(fenced[1] if fenced else raw)
    except (ValueError, RecursionError):
        return None


def prompt(h, root, slug):
    folder = h._dir(root, slug)
    start = h._state(folder / "start.json", {})
    codex = start.get("host") == "codex"
    if start.get("hook_free") or not start.get("codex_session" if codex else "session"):
        return
    if h._route_of(root, slug) not in ("fix", "standard"):
        return
    review = h._state(folder / "review.json", None)
    if review and review.get("verdict", {}).get("findings"):
        return
    state = status(review, h.load_task(root, slug))
    if state == "pending":
        print("Wait for the independent review before implementing.")
    elif state != "completed":
        wanted = (start.get("models") or {}).get("review")
        model = f" on {wanted}" if wanted else ""
        if codex:
            print(f"Independent review {state}. If enabled, use the herd-reviewer profile{model} per codex.md. "
                  "Otherwise self-review and report independent review unavailable.")
        else:
            print(f"Independent review {state}. Call herd:herd-reviewer{model} on this task.toml via Agent with "
                  "run_in_background: false. Request REVIEW CLEAR or REVIEW GAP lines. Wait before editing. Follow step 5 of herd:run.")


def summary(h, root, slug):
    path = Path(h._dir(root, slug)) / "review.json"
    if not path.exists():
        return ""
    record = h._state(path, {})
    state = status(record, h.load_task(root, slug))
    links = [f"R{i} for {g['criterion']}" for i, g in enumerate(record.get("verdict", {}).get("findings", []), 1)]
    if record.get("model_matches") is False:
        state += " (reported model differs from requested review model)"
    return "Independent review " + state + (" (" + ", ".join(links) + ")" if links else "")


def problems(h, root, slug, ev):
    path = Path(h._dir(root, slug)) / "review.json"
    if not path.exists():
        return []
    record = h._state(path, {})
    task = h.load_task(root, slug)
    state = status(record, task)
    if state in ("pending", "unverified"):
        return []  # telemetry only, no mandatory independent review
    if state == "invalid":
        return ["invalid review receipt: run the reviewer again"]
    gaps = record.get("verdict", {}).get("findings", [])
    results = {r["id"]: r for r in ev["results"]}
    errors = []
    for i, gap in enumerate(gaps, 1):
        cid = f"R{i}"
        row = results.get(cid, {})
        check = row.get("check", "")
        linked = any(c["id"] == cid and c.get("review_of") == gap["criterion"] for c in task["criteria"])
        if (not linked or gap["criterion"] not in results or row.get("source") != "agent-proposed"
                or not h._check_key(check) or row.get("status") != "passing" or row.get("zero_tests")
                or any(h._check_key(check) == h._check_key(other.get("check", ""))
                       for key, other in results.items() if key != cid)):
            errors.append(f"review finding {cid} on {gap['criterion']}: {gap['gap']} — add a distinct passing "
                          f"agent-proposed check with id {cid} and review_of = {json.dumps(gap['criterion'])}, then run `herd verify`")
    return errors
