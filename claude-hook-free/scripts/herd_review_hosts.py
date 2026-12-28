"""Translate host-specific hook events. Only a task owned by this session may receive a review."""
import os
import re
from pathlib import Path


def owns(h, start, host, session):
    if start.get("hook_free") or start.get("host", "claude") != host:
        return False
    if host == "codex":
        return start.get("codex_session") == session
    return h._owned_by(start, session)


def claude_result(h, hook, session, agent):
    """Use only the child log at Claude's expected location, never a caller-supplied message."""
    home = Path(session).with_suffix("") / "subagents" / f"agent-{agent}.jsonl"
    if home.is_symlink() or not home.is_file() or home != Path(hook.get("agent_transcript_path") or ""):
        return None
    models = h.log_models(home, sidechain=True)
    return dict(model=models[-1] if models else None, message=h.herd_redtests.final_text(home, {}))


def normalize(h, hook):
    host = "codex" if os.environ.get("HERD_HOST") == "codex" else "claude"
    kind = hook.get("hook_event_name")
    agent = hook.get("agent_id")
    session = hook.get("session_id" if host == "codex" else "transcript_path")
    if kind not in ("SubagentStart", "SubagentStop") or not isinstance(session, str) or not session.strip():
        return None
    if not isinstance(agent, str) or not re.fullmatch(r"[\w-]+", agent) or agent == session:
        return None
    event = dict(host=host, session=session, agent_id=agent, phase="start" if kind == "SubagentStart" else "stop")
    if kind == "SubagentStop":
        if host == "codex":
            if hook.get("stop_hook_active") or not hook.get("turn_id"):
                return None
            result = dict(model=hook.get("model"), message=hook.get("last_assistant_message"))
        else:
            result = claude_result(h, hook, session, agent)
        if result is None:
            return None
        event.update(result)
    return event


def dispatch(h, root, hook):
    event = normalize(h, hook)
    if not event:
        return
    tasks = []
    for r in [Path(root)] + [Path(p) for p in h.elsewhere(root).values()]:
        slug = h.active_slug(r)
        if slug and not h.cancelled(r, slug):
            start = h._state(h._dir(r, slug) / "start.json", {})
            if owns(h, start, event["host"], event["session"]):
                tasks.append((r, slug))
    if len(tasks) != 1:
        return
    r, slug = tasks[0]
    with h.lifecycle_lock(r):
        start = h._state(h._dir(r, slug) / "start.json", {})
        if h.active_slug(r) == slug and not h.cancelled(r, slug) and owns(h, start, event["host"], event["session"]):
            h.herd_review.apply_event(h, r, slug, event)
