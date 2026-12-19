# Install Herd in Codex

With Python 3.11+ and a recent Codex CLI, add the repository marketplace and install Herd.

```sh
codex plugin marketplace add Beovulfo/herd-sdlc
codex plugin add herd@herd-sdlc
```

Open Codex in your Git project and trust Herd's hooks via `/hooks` to enable the guard, patch tracking, and optional lint.
In a new session, use the skill picker (`$`) to select Herd's `run` skill and give it a goal. Herd also provides `criteria` and `evidence` skills.
Codex designs and builds in the current session, takes the verbatim request via `--request`, and tracks prior `apply_patch` edits when the transcript is available. Start the skill before editing.

Codex may require approval for Git metadata changes such as creating the task branch, updating the
local exclude file, or committing. Approve only the Git operations needed by the task.

To run Codex unattended and check the result from outside its session:
`python3 <plugin folder>/scripts/herd.py supervise -- codex exec "Use the herd run skill: <goal>"`. It exits 0 only when
Herd's own rules find the task done ([how it works](how-it-works.md#supervising-an-unattended-run)). Add `--json` to
`codex exec` and `--max-tokens T` to supervise to cap tokens: Codex reports tokens, not dollars, in its
`turn.completed` events. The plugin's Stop hook (trusted with the others in `/hooks`) never blocks: it appends one
line to the active task's `stops.jsonl` when a turn ends before `herd done`.
