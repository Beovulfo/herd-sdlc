git push gets past the guard sometimes

These all run the denied command in a real shell, but the guard lets them through during a task:
`(cd sub); git push`, `x=$(date); git push --force`, `x="$(echo ")"; git push)"`, `git clean --f`, `git clean --fo`,
and `chmod -w .herd/active`. Each should be denied like the plain command. Commands the guard allows today must stay
allowed.

## Behaviour the hidden tests check (added for the eval)

- Commands denied today stay denied, also when a quote or `$(` is never closed: `x=$(git push`, `(git push`, `echo 'a; git push`.
- Also denied: `(ls)&& git push`, `(ls)|git push`, `x=$(ls)&&git push`, process substitution (`cat <(git push)`,
  `diff a >(git push)`), a nested `x="$(echo "$(date)"; git push)"`, a group `{ git push; }`, `chmod -R -w .herd/active`,
  `chmod a-w .herd/tasks/t1/notes.jsonl`, `git push --fo` and `git commit --no-v -m x`, and any chain of such wrapped
  parts that holds a denied command.
