# Hook-free Herd releases

Build both marketplace packages from the same Herd release checkout with Python 3.11 or later.

```sh
python3 scripts/package_hook_free.py dist
```

The two ZIPs contain the same skills and Python CLI. Each has its host's manifest and a
`scripts/hook-free` marker. The marker makes new tasks use the current session for design and
build and take the original request from `--request`. Standard tasks still require the second-look
answers, and `herd done` still requires fresh, passing evidence. The Claude Code package runs design
and build in one Sonnet session with no model split: new tasks record `sonnet` for both, and
`herd status` says the session must run on Sonnet. Herd cannot see the session model without hooks,
so this is by instruction only. Codex tasks are unchanged. Start Herd before editing.
Hook-free editions have no hooks: no guard, no preinit and no lint hook, no design hook and no Stop hook
(which only records early stops in the full plugins). To catch a run that stops early or claims done, run it under
`herd supervise` ([how it works](how-it-works.md#supervising-an-unattended-run)). Automatic
edit blocking, pre-init patch tracking, and lint after edits are available in the full plugin through
the repository marketplaces.

## Submit to the public directories

- **Codex.** Upload the Codex ZIP in the [OpenAI Platform Plugins dashboard](https://platform.openai.com/apps).
  Select the verified publisher, complete the listing and review details, and submit for review.
  Publish the approved version from that dashboard. See the [submission guide](https://developers.openai.com/plugins/deploy/submission).
- **Claude Code.** Use the [Claude directory management portal](https://claude.ai/directory/manage)
  to submit the Claude Code package for review. Give it the plugin path `claude-hook-free`: the
  committed folder, rebuilt with `python3 scripts/package_hook_free.py --folder claude-hook-free`
  after any change under `plugin/` (a test fails when it is stale). See the [community marketplace](https://github.com/anthropics/claude-plugins-community)
  for the official submission link.

Use the same release version on both listings and rebuild from the corresponding Git tag for
updates. Use one edition per host in a session so the same Herd skill is installed only once.

## Directory status

The Claude portal reads the repository folder `claude-hook-free`, not a ZIP. Its validation at main@bc5bd4c blocks `scripts/herd.py`, because scripts are accepted only from Verified organizations. It also flags a credential use and a too-complex script. So the Anthropic directory listing waits on organization verification. OpenAI submission needs organization verification too (Individual or Business).
