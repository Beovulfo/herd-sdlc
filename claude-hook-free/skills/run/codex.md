# Run Herd on Codex

On Codex, let `<plugin-root>` be the absolute directory two levels above this skill's directory.
Use `HERD_HOST=codex python3 "<plugin-root>/scripts/herd.py" <command>` for every Herd call,
substituting that path literally. Keep the tool's working directory set to the project or task worktree.

For the run skill, design and build in this session. Keep the second-look answers and every evidence step.
The run skill's Claude Code model routing does not apply. Run checks in the project or task worktree.

If Codex blocks a required Git write, use its normal approval flow for that operation.
If init warns that it could not create the branch, create the printed branch before building.
