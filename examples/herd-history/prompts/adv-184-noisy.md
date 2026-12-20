herd init after cancle uses wrong base?????

so i cancelled a task (herd cancel --reason "wrong aproach") and then started a new one with herd init from main and
the PR base it recorded is the OLD task branch not main. pr then targets herd/old-thing which is gone after i deleted
it. pls fix

```
$ python3 plugin/scripts/herd.py cancel --reason "wrong aproach"
cancelled old-thing
$ git switch main
Switched to branch 'main'
Your branch is up to date with 'origin/main'.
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

also happens when the branch i start from has an upstream but is not pushed?? not sure
