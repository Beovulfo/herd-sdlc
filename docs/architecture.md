# Architecture

How the pieces of Herd 0.23.0 connect: the human, `herd supervise` outside the agent's session, the coding agent
(Claude Code or Codex with the Herd plugin), the `herd` CLI, its state in `.herd/tasks/<slug>/`, and the repository
with GitHub.

```mermaid
flowchart TB
    subgraph HUMAN["1. Human"]
        direction LR
        H1["Goal and success criteria,<br/>each with a check"]
        H2["Hidden acceptance tests,<br/>in a folder outside the repo"]
        H3["Reviews the evidence<br/>and the pull request, merges"]
    end

    subgraph SUP["2. herd supervise: outside the agent's session"]
        direction LR
        S1["Launch attempt N<br/>own process group"]
        S2["Limits<br/>--max-minutes, --max-cost,<br/>--max-tokens: SIGTERM, SIGKILL"]
        S3["Verdict<br/>done_problems() + acceptance run<br/>in a temp copy of the tree"]
        S4["Retry<br/>--attempts N, no-progress stop,<br/>prompt = resume brief"]
        S1 --> S2 --> S3 -->|incomplete| S4 -->|next attempt| S1
    end

    subgraph AGENT["3. Coding agent: Claude Code or Codex, with the Herd plugin"]
        direction LR
        A1["Run skill<br/>criteria, red, build,<br/>attacks, herd done"]
        A2["Claude Code only:<br/>herd-designer, herd-builder<br/>subagents on the [models]"]
        A3["Hooks<br/>preinit, guard, lint, Stop record<br/>+ design hook on Claude Code"]
        A1 --> A2
    end

    subgraph HERD["4. herd CLI and its state"]
        direction LR
        C1["herd init, check, verify, done,<br/>status, reopen, cancel, pr,<br/>resume-brief"]
        T1[".herd/tasks/SLUG<br/>task.toml, evidence.json, red.json,<br/>frozen.json, notes.jsonl, supervise.json,<br/>acceptance.json, stops.jsonl"]
        C1 -->|writes| T1
    end

    subgraph REPO["5. Repository and GitHub"]
        direction LR
        R1["Working tree<br/>branch herd/SLUG"]
        R2["gh: pull request<br/>with the evidence, CI"]
        R1 -->|herd pr| R2
    end

    H1 -->|"/herd:run or --prompt"| S1
    H2 -->|"--acceptance DIR"| S3
    S1 -->|"claude -p / codex exec"| A1
    A1 -->|runs| C1
    A1 -->|edits code| R1
    C1 -->|runs the checks in| R1
    A3 -.->|"guard: denies edits to"| T1
    A3 -->|"Stop: appends a line to stops.jsonl"| T1
    S3 -->|reads, records supervise.json| T1
    S4 -->|herd resume-brief| C1
    S3 -->|"verdict, exit code, cost"| H3
    R2 -->|"evidence, CI"| H3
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
