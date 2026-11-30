# Herd Docs Route: docs-only tasks in one pass

Status: draft for the owner's review (issue #227). No plugin code changes until the owner approves this design and
the version freeze ends (Herd stays at 0.18.0 until 2026-12-07).

## Overview

A docs-only task is a change to documentation only, such as a README caption. Today Herd runs it like a program
change: the designer declares inputs, logs six attacks and an owned example, and the attack rules then block on
checks that cannot apply to prose. This design adds a docs route. The designer chooses it at `herd init`, before
any code. Herd confirms it by code from the changed paths at every `herd verify`, skips the rules that need a
program, and runs the checks a doc still needs: its links, the shell commands it shows, its numbers, and the
project's privacy check. It also fixes a bug: an `n/a` other-reading note logged after the first verify shows as
"its command fails", with no word on how to get past it.

Terms, explained once:
- **changed paths**: the files `herd verify` sees as changed since `herd init`, including deleted and renamed
  ones.
- **prose file**: a file ending in `.md` or `.rst`, outside any directory whose name starts with a dot, and not
  an agent instruction file (D1).
- **owned freeze**: since Herd 0.15.0 the other-reading note and the designer's hand-solved cases in
  `.herd/tasks/<slug>/owned/` are frozen at the first `herd verify`; a change needs
  `herd note --owned-changed "<reason>"` (`owned_step`, `_owned_diff`, `docs/designs/herd-owned-checks.md`).

## Problem

Evidence from issue #225 (PR #226, 2026-11-30): a one-paragraph README caption change took 3 headless sessions,
2 human decisions, 7.6 minutes and $0.60.

| Session | Builder | Time | Cost | Ended with |
|---|---|---|---|---|
| 1 | Haiku | 183 s | $0.218 | Stop gate blocked 3 times on other-reading; asked the human |
| 2 | Haiku | 69 s | $0.019 | logged other-reading as n/a; `herd verify` still showed it failing; asked again |
| 3 | Sonnet | 204 s | $0.366 | the human approved removing `[[inputs]]`; `herd done` passed |

Source: the last (`result`) line of each `~/Documents/beovulfo/agent-kennel/runs/collie/spawn/*gif-caption*.jsonl`.

What happened, from `notes.jsonl` and `stopped.json` in `~/Documents/beovulfo/herd-gif-caption/.herd/tasks/gif-caption/`:

1. The designer declared an `[[inputs]]` entry for the caption, which reads no user input. With inputs listed,
   other-reading cannot be n/a (`attack_problems`: "other-reading marked n/a, but the task lists inputs").
2. Other-reading needs `--example "<cmd> {in}"` with `--cases` (`REQUIRED_PROGRAMS`, `missing_programs`). The only
   program was the designer's own oracle `owned/caption_check.py`, and the reach check G4 (`owned_reach`) refuses
   an `--example` that names the owned folder. Note at 08:21:05: "other-reading needs a program that is not the
   owned oracle; a docs-only change has none."
3. The Stop gate said "other-reading (its command fails)". The real fault was the reach check: `attack_problems`
   maps every `failing` state to "its command fails".
4. Session 2 logged `n/a: the caption is docs-only text ...` (08:22:09). `herd verify` still showed other-reading
   as failing (the bug below).
5. Session 3 removed `[[inputs]]` with the human's approval (08:24:27), logged `--owned-changed` (08:24:51), and
   `herd done` passed.

Related: a docs-only request must not run the repo test suite (Collie rule since 2026-11-24; PR #28 paid about
7.5 minutes per `herd verify` for it). Herd itself never decides that from the changed paths.

### The bug: an n/a other-reading note after the freeze shows as "its command fails"

Cause, in `plugin/scripts/herd.py` on main (0.18.0, b54f739): `owned_step` compares the latest other-reading note
with the one frozen at the first verify (`_owned_diff`, fields `OWNED_NOTE_FIELDS`). A new `n/a:` note changes
`--text` (and drops `--check`, `--example`, `--cases`), so `_owned_diff` returns "the other-reading note is frozen
since the first herd verify: changed --text". `verify` passes that to `_mark_owned`, whose `_owned_fail` sets the
latest other-reading entry to `failing` whatever its status was, so the `na` entry becomes `failing`.
`attack_problems` then reports "other-reading (its command fails)": the note has no command, the fault text is
not shown, and the way out (`herd note --owned-changed`) is never named. Freezing the note is right (it stops a
builder from swapping a failing example for `n/a:` unseen); the state and the message are wrong.

Reproduction, from the repository root on main (it uses the fixture of `tests/test_owned.py`):

```sh
T=$(mktemp -d)
cat > "$T/repro.py" <<'EOF'
import sys, unittest
sys.path.insert(0, ".")
from tests.test_owned import Case
from tests.test_herd_cli import run_herd
from scripts import herd

class Repro(Case):
    def test_na_after_freeze(self):
        self.frozen()  # other-reading with --check, --example, --cases; the first verify freezes it
        p = run_herd(self.root, "note", "--tried", "--attack", "other-reading", "n/a: the task reads no user input")
        assert p.returncode == 0, p.stderr
        a = self.entry()  # runs herd.verify, takes the latest other-reading entry
        print("status:", a["status"], "| fault:", a.get("owned_fault"))
        gate = [x for x in herd.problems(self.root, "t1") if "adversarial pass incomplete" in x][0]
        print("gate:", gate[gate.index("other-reading ("):][:40])
        self.assertIn("owned-changed", gate)  # the gate must name the way out

unittest.main(argv=["repro"])
EOF
python3 "$T/repro.py"
```

Output on main at b54f739 (2026-11-30):

```
status: failing | fault: the other-reading note is frozen since the first herd verify: changed --text
gate: other-reading (its command fails): each
AssertionError: 'owned-changed' not found in 'adversarial pass incomplete ...'
FAILED (failures=1)
```

After `herd note --owned-changed "the task reads no input"` the next verify shows the entry as `na` (checked the
same way on b54f739: `before: failing`, `after owned-changed: na`). So the freeze logic holds; only the state and
the gate message mislead.

## Goals

- **G1 Docs-only by code.** Herd decides a task is docs-only from the changed paths, never from the agent's
  wording, and the choice cannot be switched mid-task. Test: `test_docs_route` (new): a docs task whose changed
  paths are all prose verifies; adding, deleting or renaming a non-prose file fails `herd verify` with
  "docs route: <path> is not a prose file"; editing `route` in `task.toml` after init fails with "route changed
  since herd init".
- **G2 No inapplicable rules.** A docs task needs no `[[inputs]]`, no owned cases and none of the five attacks
  that need a program; the second look stays. Test: `test_docs_route_rules` (new): a docs task with no attack
  notes passes the first verify and `herd done`; one with `[[inputs]]` fails `herd check`; one without
  `ANSWERS.md` fails the first verify.
- **G3 A doc's claims are still checked.** In every changed prose file Herd checks each relative link, the
  first word of each shell command in an added or changed fenced shell block, the numbers on added lines
  (recount needs a red-first criterion when one has a digit), and the project's privacy command when `herd.toml`
  sets one. Test: `test_docs_checks` (new): a broken link, a link to a deleted file, a missing command, a digit
  without a recount criterion, and a failing privacy command each make `herd done` refuse with one named problem.
- **G4 The n/a bug is fixed.** An n/a other-reading note logged after the freeze shows as `frozen` with the
  fault text and the next step (`herd note --owned-changed "<reason>"`), never as "its command fails"; after the
  owned-changed note it shows as n/a. A reach-check fault shows its own text. Test: the reproduction above as
  `test_owned.TestNaAfterFreeze` (new), extended with the owned-changed step.
- **G5 One pass on the #225 task.** A Haiku builder finishes the #225 request on the docs route in one session
  with no human decision. Test: a replay of the #225 request against a Herd build with this design, measured once
  and quoted in the CHANGELOG, never a criterion.

## Non-Goals

- Checking that prose is true to what it describes (the caption against the video). A human reads it; the PR
  evidence says so.
- A word list of any kind: no banned phrases, no reading of the agent's notes or of the doc's wording (P5). The
  privacy check is the project's own command, not a list shipped by Herd.
- Choosing the route from the request text. The designer chooses; code confirms.
- Inline code spans in sentences (`` `herd verify` `` in a paragraph). They mix commands, branch names and globs,
  and Herd does not guess which is which. Subcommands and flags are out of reach too. The designer covers them
  with a criterion when the doc depends on them.
- Images and other binary files. A task that changes one (a new recording) takes the standard route.
- `.txt` files: `requirements.txt` and `CMakeLists.txt` are behaviour.
- A Herd warning when a docs criterion runs the repo test suite. `herd detect` returns ecosystem conventions
  (`test` can be `pytest` or `None`), not the project's real command, so an exact match misses `python3 -m
  unittest`. The docs route already makes the suite unnecessary; a follow-up issue can decide a structural rule.
- Changing the quick route. It stays one file, one criterion.
- Any change under `plugin/` before 2026-12-07.

## Open Questions

1. Should the docs route be the default when the designer does not choose and every changed path is prose?
   Proposed: no. The route is chosen before code (shift left), and a standard task that happens to touch only
   prose keeps its stricter rules (P3).
2. Should `[docs] privacy` also run on standard tasks that change prose? Proposed: not in v1; it is cheap to add
   once a docs task has used it.

## CUJs (Critical User Journeys)

### CUJ 1: README caption (the #225 task)
The designer runs `herd init gif-caption "<goal>" --docs`. `task.toml` gets `route = "docs"` and no `inputs`;
`start.json` records `"route": "docs"`. It writes C1 to C5 as in #225 and the second look in `ANSWERS.md`. The
first `herd verify` needs no attack notes, and red first runs as on the standard route. The builder edits
`README.md`. `herd verify` confirms every changed path is prose, runs the criteria, checks the links in
`README.md` and runs `[docs] privacy`. The added line has a digit (`0.14.1`), so recount needs a criterion: C1
(`grep -n "recorded on Herd 0.14.1" README.md`) failed red first, so the designer's `--covered-by C1` counts.
`herd done` passes in the first session.

### CUJ 2: A docs task that turns out to need code
On the docs route the builder also edits `scripts/build.py`. `herd verify` fails: "docs route: scripts/build.py
is not a prose file; this task needs the standard route: `herd cancel`, then `herd init <new-slug>` without
`--docs`" (`herd init` refuses a slug whose folder exists, and `herd cancel` keeps the folder). The rules are
never weakened mid-task.

### CUJ 3: A doc that names a command that does not exist
The builder adds a fenced `sh` block with `hred verify`. `herd verify` fails: "README.md:42: `hred` is not a
command here (not on PATH, not a file in the repo, not a shell builtin)". A typo in a subcommand
(`herd verfiy`) passes this check; the designer's criterion catches it, for example `herd verfiy --help` must
exit 0.

### CUJ 4: The n/a bug on the standard route
A standard task freezes its other-reading note at the first verify. The human later approves that the task has
no input; the builder removes `[[inputs]]` and logs `n/a:`. `herd verify` shows "other-reading frozen: the
other-reading note is frozen since the first herd verify: changed --text; log
`herd note --owned-changed \"<reason>\"`". The builder logs it, and the next verify shows other-reading as n/a.

### CUJ 5: Prose that is behaviour
Herd's own `plugin/skills/**/*.md` are behaviour, tested by the suite. Built in, `SKILL.md`, `CLAUDE.md` and
`AGENTS.md` and everything under a dot-directory (`.claude/`, `.github/`) are never prose. herd-sdlc's
`herd.toml` adds `[docs] code = ["plugin/skills/**", "plugin/agents/**"]`; a docs task that edits a skill
reference file fails the path check.

## Design

### D1 How Herd decides a task is docs-only (code, from the changed paths)

- New: `herd init <slug> "<goal>" --docs` writes `route = "docs"` to `task.toml` and `"route": "docs"` to
  `start.json` (the file Herd's guard already protects). `validate_task` accepts `docs` next to `quick` and
  `standard`. `verify` and `problems()` refuse when the two differ: "route changed since herd init". The route
  is chosen at init, before any code, so the design steps that do not apply are never asked for (P15).
- New: `docs_paths_fault(root, start, cfg)` returns the first changed path that is not a prose file, or `None`.
  Its path list comes from `git diff --name-status <start head>` plus untracked files, so deleted files and both
  sides of a rename count (`changed_since` drops paths that no longer exist, so it is not enough). When the
  changes cannot be told (no commit at init, `task_changes` returns `None`), it fails closed: "docs route needs a
  commit at herd init". Files already dirty at init and unchanged since are skipped, as in `task_changes`.
- A prose file ends in `.md` or `.rst` (a new tuple `PROSE_EXT`; `OWNED_SKIP_SUFFIX` also has `.txt` and
  `DOC_EXT` has config files), has no path part starting with `.`, is not named `SKILL.md`, `CLAUDE.md` or
  `AGENTS.md` (agent instructions are behaviour), and matches none of the new `herd.toml` key `[docs] code`
  (globs, matched with `herd_triage.glob_match`; on Python 3.11 and 3.12 its fallback handles `*`, `?` and `**`
  but not `[seq]`). Paths under `.herd/` are Herd's state and skipped, as in `is_code`. These are paths, not
  wording (P5).
- `verify` runs it on a docs task. A fault fails the verify (CUJ 2) and `herd done` refuses with the same text.
  It is re-checked at every verify, so a later code edit cannot keep the lighter rules. Cost: one `git diff
  --name-status`, a few milliseconds.

### D2 What applies to a docs task

Today `verify` sets one flag, `standard = route == "standard"` (herd.py:1903), that switches on the first-verify
attack refusal, the `ANSWERS.md` refusal and `late_attacks`; other places test `route != "quick"`
(`attack_problems`, `design_problems`, `missing_programs`, `coverage_warnings`, `input_warnings`) and would treat
`docs` as standard. The build adds one helper, `docs_route(task)`, and each place below says which value it
takes.

| Rule | Standard route | Docs route | Where in code |
|---|---|---|---|
| `[[inputs]]` | required (`inputs = []` if none) | an error in `herd check` when non-empty; `inputs = []` written by init | `validate_task`; `input_warnings` returns none for docs |
| bad-input, collision, one-bad-part, refusal, other-reading | log each, command or `n/a:` | not asked; the evidence lists each as "n/a (docs route)" | `FIRST_VERIFY_ATTACKS` refusal, `attack_problems`, `missing_programs` skip them for docs |
| recount | log, command or `n/a:` | needs `--covered-by` a criterion, or a `--check`, when an added line of a changed prose file has a digit; else not asked | new `docs_problems` |
| owned freeze and reach check G4 | on | off: no cases, no `--example` | already off: `_owned_marked` is true only for `route == "standard"` |
| second look (`herd design-brief`, `ANSWERS.md`) | required at the first verify | required: it is about the request, not the program | the `ANSWERS.md` refusal in `verify` runs for standard and docs |
| red first, `--late-red` for a guard that passes before | required | required | unchanged |
| human criteria verbatim and frozen at the first verify | yes | yes | unchanged |
| `test_budget`, `known_limits` | as today | as the standard route | `coverage_warnings`, `problems()` unchanged |

The five program attacks are skipped by code from the frozen route, not by an `n/a:` the agent writes, so no note
can be dodged or forgotten. Recount stays because numbers are the one claim in a doc that code can recompute.

### D3 The checks a docs task still runs

New `docs_checks(root, slug, start, paths)`, run by `herd verify` on a docs task after the criteria. Each finding
is one problem line with `file:line`, stored in `evidence.json` under `docs`, printed by `herd verify`, and
refused by `herd done` through `docs_problems`.

1. **Links.** Every Markdown link `[text](target)` in each changed prose file, not only on added lines (a removed
   heading or file breaks old links too). A target that is not a URL (`://`, `mailto:`) must exist, relative to
   the file. When a prose file is deleted or renamed, every tracked prose file that links to its old path is a
   finding. Anchors (`#section`) are not checked in v1 (GitHub's heading slug rule is not a spec; Known limit).
   `.rst` links are not parsed in v1.
2. **Shell commands.** Every fenced block whose info string is `sh`, `bash`, `shell` or `console` and that holds
   an added line (found with `_added_lines`, which returns the 1-based numbers of the lines added since the init
   commit, for the whole working tree against it). Each command line (after a leading `$ ` in `console` blocks;
   comments and continuation lines skipped) has a first word that `shutil.which` finds, that is a file in the
   repo, or that is in `SHELL_WORDS` (`cd`, `export`, `for`, `if`, `while`, `echo`, `set`, `source`, `.`, `T=...`
   assignments). That list names shell syntax, not the agent's wording.
3. **Numbers.** When an added line of a changed prose file has a digit, recount needs `--covered-by` a
   criterion that failed red first and is not vacuous (`vacuous()` already marks checks that run no project
   code), or its own `--check`. Herd does not parse the numbers; the criterion reproduces them from their source.
   A version or a date is a claim too.
4. **Privacy.** New `herd.toml` key `[docs] privacy = "<command>"`, run like a criterion check, with the changed
   prose files in `$HERD_DOCS_FILES` (space-separated). Herd ships no default and no list (P5); herd-sdlc sets
   its own grep. A key, not a criterion the designer must remember: it runs on every docs task.

`herd verify` prints one line, for example `Docs: 5 links, 2 commands checked; recount covered by C1; privacy
passing`. Cost: a regex pass over the changed prose files and one `stat` per link, estimated under 10 ms for a
README, plus whatever the project's privacy command costs.

### D4 The n/a bug fix (every standard task)

1. `_owned_fail` no longer writes `failing`: it keeps the note's status and sets `owned_fault`. `_attack_state`
   returns a new state `frozen` when `owned_fault` is a freeze fault, and `reach` when it is a reach fault (G4).
2. `attack_problems` maps `frozen` to "frozen: <fault>; log `herd note --owned-changed \"<reason>\"`, then run
   `herd verify`" and `reach` to the fault text ("--example names the owned cases: <path>"), never "its command
   fails". `herd verify` and the evidence show the same words.
3. Neither state counts as passing or n/a, so the freeze is as strong as today (P3). After an `--owned-changed`
   note `owned_step` re-freezes at the next full verify (today's rule), and the `n/a:` note counts as n/a.
4. Unchanged: other-reading `n/a` with inputs listed is refused.

## Order

1. D4, the bug fix, with `TestNaAfterFreeze` from the reproduction. Small, standard route only, independent.
2. D1 and D2: `--docs`, the frozen route, the path check, the skipped rules. One PR.
3. D3: links and commands, then numbers and privacy. One PR.
4. Skill and docs: `SKILL.md` step 1 gets one line ("only `.md` or `.rst` files change: `herd init ... --docs`");
   the README settings table gets `[docs] code` and `[docs] privacy`; `adversarial.md` gets one line that the docs
   route skips it.
5. G5: replay the #225 request on Haiku once; quote the result in the CHANGELOG.

Each step is one Herd task and one PR with a version bump, after 2026-12-07.

## Alternatives Considered

- **Infer docs-only at `herd verify`, no `--docs` flag.** Rejected: the attacks are logged before the first verify,
  before any file changes, so inference comes too late to spare the design steps (P15).
- **Let the agent log `n/a:` for every attack on a docs task.** That is what #225 tried. It needs the agent to
  know the rule, and the n/a text is free wording Herd cannot judge (P4, P5).
- **Widen the quick route to several criteria.** The quick route skips the second look, which a docs task still
  needs, and it would change the quick route's contract for code tasks.
- **Allow an `--example` that names the owned oracle on docs tasks.** It keeps an attack with nothing to attack
  and weakens the reach check for everyone.
- **Make privacy a criterion the designer writes.** Simpler (no key), but it depends on the designer remembering
  it on every docs task, the kind of rule P4 moves into code.
- **Drop the shell-command check.** Simpler, but the issue asks that commands named in the doc exist; the first
  word is the part code can decide without guessing.
- **Accept an n/a note after the freeze without `--owned-changed` when the task has no inputs.** Rejected:
  `inputs` is not frozen, so a builder could remove the inputs and the example together.

## Risks and Mitigations

| Risk | Mitigation |
|---|---|
| A designer picks `--docs` to escape the attacks on a code task | D1 fails every verify while a non-prose path is changed, deleted or renamed; the route is frozen in `start.json` |
| Prose that is behaviour in a project Herd does not know (prompt templates in `.md`) | built-in exclusions (dot-directories, `SKILL.md`, `CLAUDE.md`, `AGENTS.md`) plus `[docs] code`; the README documents it |
| The command check fails on a valid line (a function defined earlier, an alias) | it checks only the first word; a finding names `file:line`; Known limit in the CHANGELOG |
| A builder relabels a shell block as `text` to skip the check | the block's info string is in the diff the human reviews; Known limit |
| Any digit triggers recount | a version or date is a claim too; `--covered-by` a criterion that greps the source is one line |
| A Haiku designer still declares `[[inputs]]` on a docs task | `herd check` errors on the docs route, before the first verify |
| The new `frozen` state breaks callers that expect `failing` | the build runs `tests.test_owned` and every test module that reads attack states |

## Not proven

- G5, one pass on Haiku, is a prediction until the replay runs.
- The 10 ms cost of D3 is an estimate, not measured.
- Whether `shutil.which` is the right lookup on Windows (Herd is tested on macOS and Linux).
- That the built-in prose exclusions cover the agent instruction files of other tools.

## Sources

- Issue #227 (this design's Goal, Problem, Success criteria and When done); issue #225 and PR #226.
- `~/Documents/beovulfo/herd-gif-caption/.herd/tasks/gif-caption/`: `notes.jsonl` (entries 08:19:29, 08:21:05,
  08:22:09, 08:24:27, 08:24:51), `stopped.json` (problems list), `task.toml` (final, `inputs = []`).
- `~/Documents/beovulfo/agent-kennel/runs/collie/spawn/*gif-caption*.jsonl`: cost, time and result of the three
  sessions.
- `plugin/scripts/herd.py` on main at b54f739 (Herd 0.18.0), existing names: `ATTACKS`, `FIRST_VERIFY_ATTACKS`,
  `REQUIRED_PROGRAMS`, `OWNED_NOTE_FIELDS`, `OWNED_SKIP_SUFFIX`, `DOC_EXT`, `is_code`, `changed_since`,
  `task_changes`, `validate_task`, `input_warnings`, `coverage_warnings`, `run_attacks`, `vacuous`, `_owned_fail`,
  `_mark_owned`, `_owned_marked`, `owned_step`, `_owned_diff`, `owned_reach`, `_added_lines`, `_attack_state`,
  `attack_problems`, `design_problems`, `missing_programs`, `problems`, `verify`, `init_task` (refuses an existing
  slug), `cancel_task` (keeps the folder). `plugin/scripts/herd_triage.py`: `glob_match`.
  `plugin/scripts/herd_detect.py`: `detect`.
- New names in this design: `--docs`, `route = "docs"`, `start.json` `route`, `docs_route`, `docs_paths_fault`,
  `PROSE_EXT`, `docs_checks`, `docs_problems`, `SHELL_WORDS`, `[docs] code`, `[docs] privacy`, `$HERD_DOCS_FILES`,
  the `frozen` and `reach` attack states, the tests named in Goals.
- `plugin/skills/run/SKILL.md` steps 1 to 3, `plugin/skills/run/adversarial.md` (other-reading and n/a rules),
  `plugin/skills/run/quick.md`.
- `docs/designs/herd-owned-checks.md` (the owned freeze and G4); `docs/designs/herd-guardrails.md` (format).
- EGM review of the first draft (2026-11-30): codebase-details, design and zoom-out reviewers; their findings are
  applied above, except dropping the command and privacy checks (the issue asks for both).
