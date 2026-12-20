#!/bin/sh
# Model-check HerdLifecycle.tla: the code as it is at bd5003a, each invariant on its own, the fixed design, and the
# fixed design with each safeguard removed in turn (each must fail).
# Needs Java and tla2tools.jar (https://github.com/tlaplus/tlaplus/releases):
#   TLA2TOOLS=/path/to/tla2tools.jar ./run.sh
set -u
cd "$(dirname "$0")"
JAR=${TLA2TOOLS:-tla2tools.jar}
FIXES="FIX_DONE_CANCELLED FIX_ACTIVE_CLEAR FIX_INIT_LOCK FIX_DONE_RECHECK"
INVS="GuardCoversOpenTask AtMostOneOpen NoDoneOnCancelled NoStaleDone"
cfg() {  # $1: the fixes turned on, $3: the invariants
  {
    echo "CONSTANTS Procs = {p1, p2}  Tasks = {a, b}  NoTask = none"
    for f in $FIXES; do
      case " $1 " in *" $f "*) echo "CONSTANT $f = TRUE";; *) echo "CONSTANT $f = FALSE";; esac
    done
    echo "SPECIFICATION Spec"
    echo "INVARIANTS $3"
  } > "$2"
}
run() {  # $1: label, $2: fixes on, $3: invariants (default all)
  mkdir -p out
  cfg "$2" out/"$1".cfg "${3:-$INVS}"
  java -XX:+UseParallelGC -cp "$JAR" tlc2.TLC -noGenerateSpecTE -deadlock -workers 1 -config out/"$1".cfg \
       -metadir out/"$1".states HerdLifecycle.tla > out/"$1".txt 2>&1
  verdict=$(grep -o "Invariant [A-Za-z]* is violated" out/"$1".txt | head -1)
  [ -n "$verdict" ] || verdict=$(grep -o "No error has been found" out/"$1".txt | head -1)
  states=$(grep -o "[0-9]* distinct states found" out/"$1".txt | head -1)
  echo "$1: ${verdict:-no verdict, see out/$1.txt} ($states)"
}
# The code as it is: done_problems already re-reads freshness after the suite
# run (herd.py, done_problems), which the model treats as FIX_DONE_RECHECK.
for i in $INVS; do run "current-$i" "FIX_DONE_RECHECK" "$i"; done
run fixed "$FIXES"
for f in $FIXES; do
  run "without-$f" "$(echo $FIXES | tr ' ' '\n' | grep -v "^$f$" | tr '\n' ' ')"
done
