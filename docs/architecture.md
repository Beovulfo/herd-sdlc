# Architecture

How the pieces of Herd 0.23.0 connect: the human, `herd supervise` outside the agent's session, the coding agent
(Claude Code or Codex with the Herd plugin), the `herd` CLI, its state in `.herd/tasks/<slug>/`, and the repository
with GitHub.

```mermaid
flowchart TB
    subgraph HUMAN["Human"]
        H1["Goal and success criteria<br/>(each with a check)"]
        H2["Hidden acceptance tests<br/>(a folder outside the repo)"]
        H3["Reviews the evidence and the PR,<br/>merges"]
    end

    subgraph SUP["herd supervise (outside the agent's session)"]
        S1["Attempt loop<br/>--attempts N, no-progress stop"]
        S2["Limits<br/>--max-minutes, --max-cost or --max-tokens<br/>SIGTERM then SIGKILL of the agent's group"]
        S3["Resume brief<br/>(herd resume-brief) for attempt 2+"]
        S4["Acceptance run<br/>in a temporary copy of the tree"]
        S5["Verdict from done_problems() and acceptance<br/>exit 0 complete, 1 incomplete, 3 cancelled, 4 limit"]
        S1 --> S2
        S1 --> S4 --> S5
        S5 -->|incomplete| S3 --> S1
    end

    subgraph AGENT["Coding agent: Claude Code or Codex, with the Herd plugin"]
        A1["Run skill /herd:run<br/>(criteria, red, build, attacks, done)"]
        A2["Claude Code subagents<br/>herd-designer (design model)<br/>herd-builder (build model)"]
        subgraph HOOKS["Hooks"]
            K1["preinit (Bash)"]
            K2["guard (PreToolUse)"]
            K3["lint (after edits)"]
            K4["design hook (SubagentStop, Claude Code)"]
            K5["Stop record: never blocks"]
        end
        A1 --> A2
    end

    subgraph CLI["herd CLI (plugin/scripts/herd.py)"]
        C1["init, check, verify, done,<br/>status, reopen, cancel, pr"]
        C2["resume-brief"]
    end

    subgraph STATE[".herd/tasks/SLUG (Herd's state)"]
        T1["task.toml (the agent's)"]
        T2["evidence.json, red.json, frozen.json,<br/>notes.jsonl, evidence.md"]
        T3["supervise.json, acceptance.json,<br/>stops.jsonl"]
    end

    subgraph REPO["Repository and GitHub"]
        R1["Working tree, git branch herd/SLUG"]
        R2["gh: pull request with the evidence, CI"]
    end

    H1 -->|request| A1
    H1 -->|"--prompt"| S1
    H2 -->|"--acceptance DIR"| S4
    S1 -->|"launches claude -p or codex exec"| A1
    A1 -->|runs| C1
    A1 -->|edits| R1
    C1 -->|"runs the checks"| R1
    C1 -->|writes| T2
    C1 -->|"herd pr"| R2
    K2 -.->|"denies edits to"| T2
    K2 -.->|"denies edits to"| T3
    K5 -->|appends| T3
    S5 -->|reads| T2
    S4 -->|copies| R1
    S5 -->|writes| T3
    C2 -->|reads| T2
    S3 --> C2
    R2 -->|"evidence, CI"| H3
    S5 -->|"verdict, cost, minutes"| H3
```

- **Human.** Writes the goal and success criteria (each with a check), may keep hidden acceptance tests in a folder
  outside the repository, and reviews the evidence and the pull request. Herd never merges.
- **`herd supervise`.** Launches `claude -p` or `codex exec` in its own process group and decides done afterwards
  from `done_problems()` (the rules `herd done` applies) and, with `--acceptance DIR --acceptance-cmd CMD`, from the
  hidden tests run in a temporary copy of the tree. `--attempts`, `--max-minutes` and `--max-cost` (Claude Code) or
  `--max-tokens` (Codex) bound the run; a retry gets `herd resume-brief` as its prompt. Each attempt is recorded in
  `supervise.json`. Exit codes: 0 complete, 1 incomplete, 2 usage, 3 cancelled, 4 stopped by a limit.
- **Coding agent.** The run skill drives the task. On Claude Code the `herd-designer` and `herd-builder` subagents
  run on the `[models]` design and build models. Hooks: preinit, guard, lint and the Stop record on both hosts, and
  the design hook (SubagentStop) on Claude Code. The Stop record never blocks: it appends one line to `stops.jsonl`
  when a turn ends while a task is active. The hook-free editions have no hooks; supervise is their fallback.
- **`herd` CLI and state.** `init`, `check`, `verify`, `done`, `status`, `reopen`, `cancel`, `pr` and `resume-brief`
  read and write `.herd/tasks/<slug>/`. `task.toml` is the agent's; everything else is Herd's, and the guard denies
  an agent's edits to it.
- **Repository and GitHub.** Checks run in the working tree on the task's branch; `herd pr` pushes it and opens or
  updates the pull request through `gh`, ready only when CI is green.

Detail: [how it works](how-it-works.md), and [running unattended](how-it-works.md#supervising-an-unattended-run).
