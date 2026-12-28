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

## Independent review

To opt in, copy [herd-reviewer.toml](../examples/codex/herd-reviewer.toml) to `.codex/agents/herd-reviewer.toml` in
your project. Set `model` there to the reviewer model available in your client. Start the parent Codex session with
the build model you want, enable Herd's hooks and authorize delegation to that profile. The profile instructs the
reviewer to read only. It inherits the parent's permissions. See [Codex subagents](https://developers.openai.com/codex/concepts/subagents/)
and [hook inputs](https://developers.openai.com/codex/hooks/).

For example, with these models available, set `model = "gpt-6.2-sol"` in the reviewer profile, launch the parent
with `codex -m gpt-6-luna`, and record your intended split in the project's `herd.toml`.

```toml
[models]
review = "gpt-6.2-sol"
build = "gpt-6-luna"
```

Herd does not change the active Codex model. The hook's reported model is diagnostic and may reflect the host's
active model. Without a reviewer profile or supported hooks, continue with explicit self-review.

The Codex adapter matches the parent session from init and the child ID from `SubagentStart`. `SubagentStop` supplies
the last message. Claude Code instead verifies the child transcript path and reads the verdict from that log.
Both use the same criterion hashes and `REVIEW CLEAR` or `REVIEW GAP` parser. Each supported gap needs a separate
passing check (`R1`, then `R2`, with `review_of` set to the original criterion ID). A launch alone never proves review.
No API keys are needed by Herd.

## Codex Cloud

Configure the customer's repository environment in Codex Cloud before running Herd. The
customer owns its runtime, dependencies, setup scripts, secrets and services. A repository's
Dev Container is a source of requirements, not something Herd launches or provisions.
Use the cloud environment's setup mechanism to satisfy the project's prerequisites and make the
Herd plugin available through the host's supported plugin installation mechanism.

Run `herd preflight` using the plugin's CLI in the customer checkout. Follow the
[agent environment guide](../plugin/skills/run/environment.md) for deriving prerequisites from the repository.
For exact usage and optional strict validation, see the [environment contract](environment.md). A successful
preflight is not a substitute for the project's executable checks.

## Live supervisor verification (#390)

Use a normal Codex CLI logged in with ChatGPT (not an API key), with Herd installed and enabled as above. From a
checkout of this repository, prepare four disposable Git projects in a **new** directory outside your source tree:

```sh
python3 scripts/verify_codex_supervise.py /tmp/herd-codex-check --prepare
```

Open Codex in `/tmp/herd-codex-check/stop` and trust the installed Herd plugin's hooks through `/hooks`, then exit.
Trust the plugin hooks in the other fixture projects too if Codex asks. Do not copy hooks into a project, pass a
`hooks.Stop` override, or bypass hook trust. Run the four real checks (five model turns in total if successful):

```sh
python3 scripts/verify_codex_supervise.py /tmp/herd-codex-check
```

Use `--case stop`, `--case token`, `--case retry` or `--case acceptance` to run a single case. Use a fresh output
directory for another run; existing evidence is not overwritten. The driver invokes the installed plugin CLI and the
real `codex exec --trust --json --sandbox workspace-write`, with a three-minute deadline per case. It prepares the
red evidence before turning the task over to Codex, so each check tests the supervisor rather than task design.
It does not change `herd.py`, disable rules, or use a fake agent. Hidden tests are outside the acceptance project's
checkout; this is a fixture, not a security sandbox that isolates test source from a malicious agent.

| Case | Expected supervisor result |
| --- | --- |
| Stop | Exit 1; task remains incomplete; a new native Codex Stop record appears. |
| Token | Exit 4; `token-limit`; recorded tokens equal input plus output from the real JSON events. |
| Retry | Exit 0; first `done` refused; second prompt equals `herd resume-brief`; same task passes `done`. |
| Acceptance | Exit 1; `herd done` passes but the external `test_greeting` fails. |

Each `<case>-evidence/` contains the exact commands (including the actual prompt for each attempt), raw CLI output,
exit code, `supervise.json`, the applicable Stop/acceptance record, and `result.json`. A run with missing Codex turns
is `BLOCKED`, not a pass and not proof of a Herd defect. Only `PASS` for all four cases satisfies #390. Review the
synthetic logs for incidental local paths or sensitive data before attaching them to a public issue; never attach
Codex credentials, configuration or entire session logs. If a cloud executor cannot start a nested Codex sandbox,
run this on a normal local Codex installation instead.
