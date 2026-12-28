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

### Supervise a Codex Cloud attempt from your checkout

Initialize the Herd task locally and record the failing criterion with
`herd verify --red`. Run the following from the root of that task's checkout,
using the script from this branch:

```sh
python3 /path/to/herd-sdlc/scripts/supervise_cloud.py \
  --allow-file greet.txt --attempts 2 'Create greet.txt containing hello.'
```

The host sends the prompt and the current contents of each allowed text file to
Codex Cloud. Each turn returns a Git patch. The host applies it to the allowed
paths, runs Herd verification and writes evidence locally. Retry prompts come
from Herd's resume brief. Use `--env ID` to select a Cloud environment and
`--acceptance DIR --acceptance-cmd CMD` to run hidden tests on the host.

The task directory contains the supervisor report and a private cloud attempt
directory with CLI events and the remote thread ID. Treat these logs as task data.
A completed remote turn reports zero tokens on the tested CLI, so the entry
point rejects token budgets before starting a turn. Interrupting the local CLI
ends local supervision. Remote cancellation has not been confirmed.
