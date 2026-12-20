#!/bin/sh
# Model-check Herd's task lifecycle (HerdLifecycle.tla) with TLC and compare every verdict with EXPECTED below.
# Exit 0 when all match, 1 on any difference. Needs Java and tla2tools.jar (TLC), from
# https://github.com/tlaplus/tlaplus/releases (CI pins v1.7.4):   TLA2TOOLS=/path/to/tla2tools.jar tests/tla/check.sh
#
# Three kinds of run:
#   code-<invariant>   the safeguards the code has today, each invariant on its own
#   fixed              every safeguard on: all invariants must hold
#   without-<fix>      every safeguard but one: that one's invariant must break, or the model checks nothing
# When the lifecycle code changes (init, done, cancel, reopen, .herd/active), change the model and CODE_FIXES and
# EXPECTED to match. When an issue below is fixed, add its safeguard to CODE_FIXES and expect "holds".
set -u
cd "$(dirname "$0")"
JAR=${TLA2TOOLS:-tla2tools.jar}
FIXES="FIX_DONE_CANCELLED FIX_ACTIVE_CLEAR FIX_INIT_LOCK FIX_DONE_RECHECK"
INVS="GuardCoversOpenTask AtMostOneOpen NoDoneOnCancelled NoStaleDone"
CODE_FIXES="$FIXES"  # since 0.24.3 (issue #431) the code has every safeguard: lifecycle_lock in herd.py
EXPECTED="
code-GuardCoversOpenTask holds       # issues 417 and 431 fixed: done clears only its own pointer; init holds the lock
code-AtMostOneOpen holds             # issue 431 fixed: overlapping inits take turns, the second is refused
code-NoDoneOnCancelled holds         # issues 417 and 431 fixed: done refuses a cancelled task, again under the lock
code-NoStaleDone holds
fixed holds
without-FIX_DONE_CANCELLED broken
without-FIX_ACTIVE_CLEAR broken
without-FIX_INIT_LOCK broken
without-FIX_DONE_RECHECK broken
"
[ -f "$JAR" ] || { echo "tla2tools.jar not found: set TLA2TOOLS"; exit 2; }
mkdir -p out
bad=0
run() {  # $1: label, $2: fixes on, $3: invariants
  {
    echo "CONSTANTS Procs = {p1, p2}  Tasks = {a, b}  NoTask = none"
    for f in $FIXES; do
      case " $2 " in *" $f "*) echo "CONSTANT $f = TRUE";; *) echo "CONSTANT $f = FALSE";; esac
    done
    echo "SPECIFICATION Spec"
    echo "INVARIANTS $3"
  } > out/"$1".cfg
  java -XX:+UseParallelGC -cp "$JAR" tlc2.TLC -deadlock -workers 1 -config out/"$1".cfg \
       -metadir out/"$1".states HerdLifecycle.tla > out/"$1".txt 2>&1
  if grep -q "is violated" out/"$1".txt; then got=broken
  elif grep -q "No error has been found" out/"$1".txt; then got=holds
  else got=error; fi
  want=$(echo "$EXPECTED" | awk -v l="$1" '$1 == l {print $2}')
  states=$(grep -o "[0-9]* distinct states found" out/"$1".txt | head -1)
  if [ "$got" = "$want" ]; then mark=ok; else mark="MISMATCH, expected $want"; bad=1; fi
  echo "$1: $got ($states) $mark"
  [ "$got" = "$want" ] || sed -n '/Error\|violated/,$p' out/"$1".txt | head -40
}
for i in $INVS; do run "code-$i" "$CODE_FIXES" "$i"; done
run fixed "$FIXES" "$INVS"
for f in $FIXES; do
  run "without-$f" "$(echo $FIXES | tr ' ' '\n' | grep -v "^$f$" | tr '\n' ' ')" "$INVS"
done
rm -f ./*_TTrace_*
exit $bad
