Four bugs found in the 0.14.14 release review of plugin/scripts/herd.py

1. Vacuous checks: a check made only of `true`, `:`, `exit 0`, `echo ...`, `printf ...` or `test -f/-e PATH` is
   rightly vacuous, but a check that chains or substitutes another command (`echo x && python3 -m unittest`, `;`,
   `||`, a pipe, `$(...)` or backticks) is also called vacuous, though it runs real code. The same happens for an
   attack's command. The existing pipe exception for `--refuses`/`--example` must keep working.
2. `herd verify --red` passes even when the evidence records that code already existed before red. It must exit 1 and
   say that code already existed.
3. `herd verify --only C1 --red` is accepted (and `--red` is misread), though the two flags do not go together. It
   must be refused with one clear line and a non-zero exit, in either order, with no traceback.
4. `herd init` trusts a recorded PR base from an earlier task even when that branch is gone (not a local or
   remote-tracking branch) or the recorded file cannot be read, and can fail with a traceback. Such a base must be
   ignored, and the normal logic decides the base.

## Exact output (added for the eval: the hidden tests check this wording)
- Bug 2: the line says `code already existed before the first verify: FILE` (FILE is the file that existed).
- Bug 3: the line says `` `--only` cannot be used with `--red` ``, on stderr.
