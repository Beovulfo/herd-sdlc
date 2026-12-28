herd init after cancle uses wrong base?????

so i cancelled a task (herd cancel --reason "wrong aproach") and then started a new one with herd init while still on the cancelled task branch and
the PR base it recorded is the OLD task branch not main. pr then targets herd/old-thing which is gone after i deleted
it. pls fix

```
$ python3 plugin/scripts/herd.py cancel --reason "wrong aproach"
cancelled old-thing
$ git branch --show-current
herd/old-thing
$ python3 plugin/scripts/herd.py init new-thing "do the thing"
switched to new branch herd/new-thing, cut from herd/old-thing
route: fix (from triage: code in the repository and no floor rule matched)
$ cat .herd/tasks/new-thing/base
herd/old-thing
$ git branch -D herd/old-thing
Deleted branch herd/old-thing (was 3f2a9c1).
$ python3 plugin/scripts/herd.py pr
error: base branch herd/old-thing does not exist
```

If the original local branch only tracks origin/trunk and has never been pushed under its own name, the new PR should target trunk.

## Behaviour the hidden tests check (added for the eval)

- The cancelled task's branch is skipped only when it is not on the remote. If `herd/a` was pushed (`git push -u origin herd/a`) before `herd cancel a`, a following `herd init b` in the same checkout records `herd/a` in `.herd/tasks/b/base`.
- A start branch that is on the remote stays the base, as today.
