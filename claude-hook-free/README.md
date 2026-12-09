# Herd (hook-free)

Herd is an evidence-based autopilot for building software: you give a goal and success criteria,
each with an executable check, the agent delivers code, and `herd done` succeeds only when fresh
evidence passes.

## What it runs

- `python3` runs `scripts/herd.py`, the Herd command line, from this plugin.
- `git` reads and commits the project's own changes. `herd pr` also pushes the task branch with `git`.
- The project's own check commands run, as the criteria name them.
- `gh` runs only for `herd pr`, when you ask for a pull request: it opens or updates the pull request.

## What it sends

Nothing. The plugin makes no network calls of its own. The only calls that leave the machine are
the `gh` calls you start with `herd pr`.

## Hooks

This package has no hooks, no agents and no lifecycle scripts. It holds skills and one Python
script. The full plugin, with edit guards, is in the Herd repository marketplace.

Licensed under Apache-2.0. Source: https://github.com/Beovulfo/herd-sdlc
