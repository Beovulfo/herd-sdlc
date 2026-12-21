git push gets past the guard sometimes

These all run the denied command in a real shell, but the guard lets them through during a task:
`(cd sub); git push`, `x=$(date); git push --force`, `x="$(echo ")"; git push)"`, `git clean --f`, `git clean --fo`,
and `chmod -w .herd/active`. Each should be denied like the plain command. Commands the guard allows today must stay
allowed.

## Behaviour the hidden tests check (added for the eval)

- Commands denied today stay denied, also when a quote or `$(` is never closed: `x=$(git push`, `(git push`, `echo 'a; git push`.
