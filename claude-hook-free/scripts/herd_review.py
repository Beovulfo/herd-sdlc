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
    for key in ("after_red", "changed_at_stop"):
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


def lifecycle(h, root, hook):
    main, agent = hook.get("transcript_path"), hook.get("agent_id")
    if not main or not isinstance(agent, str) or not re.fullmatch(r"[\w-]+", agent):
        return
    tasks = []
    for r in [Path(root)] + [Path(p) for p in h.elsewhere(root).values()]:
        slug = h.active_slug(r)
        if slug and not h.cancelled(r, slug) and h._owned_by(h._state(h._dir(r, slug) / "start.json", {}), main):
            tasks.append((r, slug))
    if len(tasks) != 1:
        return
    r, slug = tasks[0]
    with h.lifecycle_lock(r):
        if h.active_slug(r) != slug or h.cancelled(r, slug):
            return
        path = h._dir(r, slug) / "review.json"
        task = h.load_task(r, slug)
        record = h._state(path, {})
        if hook.get("hook_event_name") == "SubagentStart":
            if record.get("verdict", {}).get("findings"):  # retries cannot erase obligations
                return
            save(path, dict(agent_id=agent, session=main, started=h.now(), criteria=snapshot(task),
                            after_red=(path.parent / "red.json").is_file()))
            return
        if (hook.get("hook_event_name") != "SubagentStop" or agent != record.get("agent_id")
                or main != record.get("session") or record.get("stopped") or "verdict" in record):
            return
        changed = snapshot(task) != record["criteria"]
        complete(h, main, agent, hook, dict(record, changed_at_stop=changed), path)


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


def complete(h, main, agent, hook, record, path):
    home = Path(main).with_suffix("") / "subagents" / f"agent-{agent}.jsonl"
    if home.is_symlink() or not home.is_file() or home != Path(hook.get("agent_transcript_path") or ""):
        return
    record["stopped"] = h.now()
    models = h.log_models(home, sidechain=True)
    raw = h.herd_redtests.final_text(home, {}).strip()
    verdict = parse_verdict(raw)
    if models and valid(verdict, record["criteria"]):
        record.update(model=models[-1], completed=record["stopped"], verdict=verdict)
    else:
        record["reason"] = ("missing-model" if not models else "empty-transcript" if not raw else
                            "unstructured" if verdict is None else "invalid-verdict")
    save(path, record)


def prompt(h, root, slug):
    folder = h._dir(root, slug)
    start = h._state(folder / "start.json", {})
    if not start.get("session") or h._same_session(start) or h._route_of(root, slug) not in ("fix", "standard"):
        return
    review = h._state(folder / "review.json", None)
    if review and review.get("verdict", {}).get("findings"):
        return
    state = status(review, h.load_task(root, slug))
    if state == "pending":
        print("Wait for the independent review before implementing.")
    elif state != "completed":
        print(f"Independent review {state}. Now call herd:herd-reviewer on this task.toml via Agent with "
              "run_in_background: false. Request REVIEW CLEAR or REVIEW GAP lines. Wait before editing. Follow step 5 of herd:run.")


def summary(h, root, slug):
    path = Path(h._dir(root, slug)) / "review.json"
    if not path.exists():
        return ""
    record = h._state(path, {})
    state = status(record, h.load_task(root, slug))
    links = [f"R{i} for {g['criterion']}" for i, g in enumerate(record.get("verdict", {}).get("findings", []), 1)]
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
