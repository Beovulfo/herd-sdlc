"""Criteria coverage: how many of the behaviours a case's hidden tests check the run's own criteria name.

An audited history prompt ends with "## Behaviour the hidden tests check (added for the eval)", a list of bullets
(examples/herd-history/AUDIT.md). A bullet is covered when the run's criteria (their text and check command, from
`.herd/tasks/<slug>/task.toml`) name enough of it:

- at least half of its literals in backticks appear in the criteria, or
- at least half of its other content words (4 letters or more, not common words) do.

It is a proxy: it counts words and literals, it does not judge meaning. A bullet that starts with "Scope" says what
the eval leaves out and is not counted. evals/stored.py reports it next to each run's outcome.
"""
import re
import unicodedata

HEADING = re.compile(r"^##\s+Behaviour the hidden tests check\b.*$", re.M)
LITERAL = re.compile(r"`([^`]+)`")
WORD = re.compile(r"[a-z0-9_][a-z0-9_.-]*[a-z0-9_]")
COMMON = frozenset("""
also does each even from have into just like made make more most must names only other same says such than that the
their them then there these they this those when where which while with without within your what were will would
been being both every exit exits line lines prints print task tasks runs that's it's when whose
""".split())
MIN_SHARE = 0.5


def norm(text):
    return unicodedata.normalize("NFKC", text).casefold().replace("`", "").replace("'", "").replace('"', "")


def bullets(prompt):
    """The bullets of the prompt's hidden-tests section, each as one line of text, Scope bullets left out. [] when the
    prompt has no such section."""
    m = HEADING.search(prompt)
    if not m:
        return []
    section = prompt[m.end():]
    nxt = re.search(r"^#{1,2}\s", section, re.M)
    section = section[:nxt.start()] if nxt else section
    out, cur = [], None
    for line in section.splitlines():
        if line.startswith("- "):
            if cur is not None:
                out.append(cur)
            cur = line[2:].strip()
        elif cur is not None and line.strip():
            cur += " " + line.strip()
    if cur is not None:
        out.append(cur)
    return [b for b in out if not b.lower().startswith("scope")]


def anchors(bullet):
    """(literals, words): the bullet's backtick literals (3 characters or more) and its content words (4 letters or
    more, not common words), each without repeats."""
    lits = [x for x in dict.fromkeys(norm(x).strip() for x in LITERAL.findall(bullet)) if len(x) >= 3]
    words = [w for w in WORD.findall(norm(LITERAL.sub(" ", bullet))) if len(w) >= 4 and w not in COMMON]
    return lits, list(dict.fromkeys(words))


def criteria_text(tasks):
    """The text and check of every criterion of every task, normalised, as one string."""
    parts = []
    for entry in tasks.values():
        task = entry.get("task") if isinstance(entry, dict) else None
        crits = task.get("criteria") if isinstance(task, dict) else None
        for c in crits if isinstance(crits, list) else []:
            if isinstance(c, dict):
                parts += [str(c.get(k)) for k in ("text", "check") if isinstance(c.get(k), str)]
    return norm("\n".join(parts))


def covered(bullet, corpus):
    """(covered, literals found, literals, words found, words) for one bullet against the normalised criteria text.
    Covered when at least half of its literals, or at least half of its content words, are in the criteria."""
    lits, words = anchors(bullet)
    seen = set(WORD.findall(corpus))
    lit_found = sum(1 for k in lits if k in corpus)
    word_found = sum(1 for k in words if k in seen)
    hit = any(total and found / total >= MIN_SHARE for found, total in ((lit_found, len(lits)), (word_found, len(words))))
    return hit, lit_found, len(lits), word_found, len(words)


def coverage(prompt, tasks):
    """(covered bullets, bullets, per-bullet rows) of a run, or None when the prompt has no hidden-tests section."""
    items = bullets(prompt)
    if not items:
        return None
    corpus = criteria_text(tasks)
    rows = [(b, *covered(b, corpus)) for b in items]
    return sum(1 for r in rows if r[1]), len(items), rows
