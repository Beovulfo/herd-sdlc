"""List what the docs name and where the code has it (issue #210). Not a test module, not in CI.

    python3 tests/doc_check.py names    every `herd` subcommand, flag and herd.toml key in README.md and
                                        docs/how-it-works.md, its match in the code, and the defaults
    python3 tests/doc_check.py links    every link in README.md (needs the network)

Exit 1 when a name or a link has no match."""
import re
import sys
import tempfile
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "plugin"))
from scripts import herd, herd_triage  # noqa: E402

DOCS = ("README.md", "docs/how-it-works.md")
FOREIGN = {"--with", "--discussion-category", "--title", "--notes-file"}  # flags of uvx and gh, not of herd


def code_spans(text):
    fences = re.findall(r"^```([^\n]*)\n(.*?)^```", text, re.M | re.S)
    blocks = [body for lang, body in fences if lang != "mermaid"]  # a diagram's [labels] name nothing
    return blocks + re.findall(r"`([^`\n]+)`", re.sub(r"^```.*?^```", "", text, flags=re.M | re.S))


def matches(span, code):
    """{name: its match in the code, or None} for one code span of a doc."""
    found = {}
    for sub in re.findall(r"(?<![\w/:.-])herd ([a-z][a-z-]*)", span):
        found[f"herd {sub}"] = f'USAGE["{sub}"]' if sub in herd.USAGE else None
    for flag in re.findall(r"(?<![\w-])--[a-z][a-z-]*", span):
        if flag not in FOREIGN:
            found[flag] = "string in code" if re.search(rf"{flag}(?![\w-])", code) else None
    for table, rest in [] if span.startswith("[[") else re.findall(r"\[(\w+)\]((?: \w+ =)?)", span):
        read = f'.get("{table}"' in code or (table == "floor" and "DEFAULT_RULES" in code)
        found[f"[{table}]"] = "table read in code" if read else None
        if rest:
            key = rest.split()[0]
            found[f"[{table}] {key}"] = "key read in code" if f'"{key}"' in code else None
    for key in re.findall(r"^(\w+) = ", span, re.M):
        found[f"key {key}"] = "key read in code" if f'"{key}"' in code else None
    return found


def defaults():
    """The names of the defaults a doc's table gets wrong, compared with the code run with no herd.toml."""
    with tempfile.TemporaryDirectory() as empty:
        actual = {
            "[models]": (herd.read_models(empty) == {"design": "sonnet", "build": "haiku"},
                         ['`design = "sonnet"`, `build = "haiku"`']),
            "[worktree] required": (herd.worktree_required(empty) is False, ["| `[worktree] required = true` | off |"]),
            "[pr] open": (herd.pr_state(empty) == "default" and herd.pr_wanted(empty), ["| `[pr] open = false` | on"]),
            "[floor]": (herd_triage.floor([], {}, herd_triage.DEFAULT_RULES)[0] == "medium",
                        ["any other path is medium"]
                        + [f"`{g}`" for globs in herd_triage.DEFAULT_RULES.values() for g in globs]),
        }
    bad = []
    for key, (code_ok, doc_says) in actual.items():
        for doc in DOCS:
            rows = [x for x in (ROOT / doc).read_text().splitlines() if x.startswith(f"| `{key.split()[0]}")]
            ok = code_ok and len(rows) == 1 and all(s in rows[0] for s in doc_says)
            print(f"default {key} in {doc}: {'matches the code' if ok else 'NO MATCH'}")
            bad += [] if ok else [f"default {key} in {doc}"]
    return bad


def names():
    code = "".join((ROOT / "plugin/scripts" / f).read_text() for f in ("herd.py", "herd_triage.py"))
    found = {}
    for doc in DOCS:
        for span in code_spans((ROOT / doc).read_text()):
            if not (span.startswith("python3 tests/mutate.py") or "mutmut" in span):
                found.update(matches(span, code))
    for name, match in sorted(found.items()):
        print(f"{name}: {match or 'NO MATCH'}")

    bad = [n for n, m in found.items() if not m] + defaults()
    print(f"{len(found)} names, {len(bad)} without a match")
    return 1 if bad or not found else 0


def slug(heading):
    return re.sub(r"[^\w\- ]", "", heading.strip().lower()).replace(" ", "-")


def links():
    text = (ROOT / "README.md").read_text()
    anchors = {slug(h) for h in re.findall(r"^#+ (.+)$", text, re.M)}
    urls = sorted({a or b for a, b in re.findall(r'\]\(([^)]+)\)|(?:href|src|srcset)="([^"]+)"', text)})
    bad = 0
    for url in urls:
        if url.startswith("http"):
            try:
                req = urllib.request.Request(url, headers={"User-Agent": "link-check"})
                with urllib.request.urlopen(req, timeout=30) as r:
                    # a missing wiki page redirects to the wiki's front page with 200
                    moved = "/wiki/" in url and r.url.rstrip("/") != url.split("#")[0]
                    result = f"redirects to {r.url}" if moved else str(r.status)
            except OSError as e:
                result = str(e)
            ok = result == "200"
        elif url.startswith("#"):
            ok = url[1:] in anchors
            result = "anchor found" if ok else "anchor MISSING"
        else:
            ok = (ROOT / url.split("#")[0]).exists()
            result = "path exists" if ok else "path MISSING"
        bad += not ok
        print(f"{result}  {url}")
    print(f"{len(urls)} links, {bad} broken")
    return 1 if bad or not urls else 0


if __name__ == "__main__":
    modes = {"names": names, "links": links}
    if len(sys.argv) != 2 or sys.argv[1] not in modes:
        sys.exit("usage: python3 tests/doc_check.py names|links")
    sys.exit(modes[sys.argv[1]]())
