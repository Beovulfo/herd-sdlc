herd.toml parsing loses the risk level

When a triage record carries a risk level Herd does not know (for example a record written by a newer Herd, or one
edited by hand to say "critical"), `herd triage` treats the task as medium risk. I think the `[floor]` table in
herd.toml is not being read correctly, because the level shown does not match what we configured. An unknown level must
never make a task look safer than it is: it must count as high.

This applies to both an unknown override and a missing level. A valid floor with no override keeps its configured level.
