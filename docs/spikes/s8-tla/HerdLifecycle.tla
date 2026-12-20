---------------------------- MODULE HerdLifecycle ----------------------------
(* The task lifecycle of one checkout, as plugin/scripts/herd.py implements it
   at bd5003a: init, verify, done, cancel and reopen, run by several sessions
   (or a session and its subagents) that share one working tree and one
   .herd/active pointer.

   Each FIX_ constant turns on one safeguard. The code as it is has only
   FIX_DONE_RECHECK (done_problems re-reads freshness after the suite run);
   all TRUE models the proposed fixes. Turning one off at a time is the
   "break it on purpose" check: TLC must then find a violation. *)
EXTENDS FiniteSets, Naturals

CONSTANTS Procs, Tasks, NoTask,
          FIX_DONE_CANCELLED,  \* done refuses a cancelled task, at its check and again at its write
          FIX_ACTIVE_CLEAR,    \* done clears .herd/active only if it names this task
          FIX_INIT_LOCK,       \* init's "another task is active" check and its write are one step
          FIX_DONE_RECHECK     \* done re-reads freshness in the same step as it writes evidence.md
                       \* (in code: a short lock around the last check and the write)

VARIABLES
  active,      \* .herd/active: a task or NoTask
  exists,      \* .herd/tasks/<t>/task.toml exists
  cancelledF,  \* .herd/tasks/<t>/cancelled exists
  finished,    \* evidence.md written by done and not reopened since
  fresh,       \* stored evidence matches the current working tree
  pc, arg,     \* per process: the step of a two-step command, and its task
  doneOnCancelled, staleDone  \* history: a bad completion happened

vars == <<active, exists, cancelledF, finished, fresh, pc, arg, doneOnCancelled, staleDone>>

Open(t) == exists[t] /\ ~cancelledF[t] /\ ~finished[t]

\* init_task, line 716: refuse while another task is active and not cancelled
OtherActive == active /= NoTask /\ exists[active] /\ ~cancelledF[active]

Init ==
  /\ active = NoTask
  /\ exists = [t \in Tasks |-> FALSE]
  /\ cancelledF = [t \in Tasks |-> FALSE]
  /\ finished = [t \in Tasks |-> FALSE]
  /\ fresh = [t \in Tasks |-> FALSE]
  /\ pc = [p \in Procs |-> "idle"]
  /\ arg = [p \in Procs |-> NoTask]
  /\ doneOnCancelled = FALSE
  /\ staleDone = FALSE

\* `herd init t`: check, then (after preflight and the regression baseline,
\* which runs the whole suite) mkdir and write .herd/active.
InitCheck(p, t) ==
  /\ pc[p] = "idle" /\ ~exists[t] /\ ~OtherActive
  /\ IF FIX_INIT_LOCK
       THEN /\ exists' = [exists EXCEPT ![t] = TRUE]
            /\ active' = t
            /\ fresh' = [fresh EXCEPT ![t] = FALSE]
            /\ UNCHANGED <<pc, arg>>
       ELSE /\ pc' = [pc EXCEPT ![p] = "init2"]
            /\ arg' = [arg EXCEPT ![p] = t]
            /\ UNCHANGED <<exists, active, fresh>>
  /\ UNCHANGED <<cancelledF, finished, doneOnCancelled, staleDone>>

InitWrite(p) ==
  LET t == arg[p] IN
  /\ pc[p] = "init2"
  /\ IF exists[t]   \* d.mkdir(parents=True) raises: the second init of one slug fails
       THEN UNCHANGED <<exists, active, fresh>>
       ELSE /\ exists' = [exists EXCEPT ![t] = TRUE]
            /\ active' = t
            /\ fresh' = [fresh EXCEPT ![t] = FALSE]
  /\ pc' = [pc EXCEPT ![p] = "idle"]
  /\ UNCHANGED <<arg, cancelledF, finished, doneOnCancelled, staleDone>>

\* `herd verify t`: run the checks; they pass
Verify(p, t) ==
  /\ pc[p] = "idle" /\ exists[t]
  /\ fresh' = [fresh EXCEPT ![t] = TRUE]
  /\ UNCHANGED <<active, exists, cancelledF, finished, pc, arg, doneOnCancelled, staleDone>>

\* any session edits project files: every task's evidence goes stale
Edit(p) ==
  /\ pc[p] = "idle"
  /\ fresh' = [t \in Tasks |-> FALSE]
  /\ UNCHANGED <<active, exists, cancelledF, finished, pc, arg, doneOnCancelled, staleDone>>

\* `herd done t` (an explicit slug is allowed): done_problems, then write
\* evidence.md and unlink .herd/active.
DoneCheck(p, t) ==
  /\ pc[p] = "idle" /\ exists[t] /\ fresh[t]
  /\ FIX_DONE_CANCELLED => ~cancelledF[t]
  /\ pc' = [pc EXCEPT ![p] = "done2"]
  /\ arg' = [arg EXCEPT ![p] = t]
  /\ UNCHANGED <<active, exists, cancelledF, finished, fresh, doneOnCancelled, staleDone>>

DoneWrite(p) ==
  LET t == arg[p] IN
  /\ pc[p] = "done2"
  /\ pc' = [pc EXCEPT ![p] = "idle"]
  /\ IF (FIX_DONE_RECHECK /\ ~fresh[t]) \/ (FIX_DONE_CANCELLED /\ cancelledF[t])
       THEN UNCHANGED <<active, finished, doneOnCancelled, staleDone>>   \* refused
       ELSE /\ finished' = [finished EXCEPT ![t] = TRUE]
            /\ active' = IF FIX_ACTIVE_CLEAR /\ active /= t THEN active ELSE NoTask
            /\ doneOnCancelled' = (doneOnCancelled \/ cancelledF[t])
            /\ staleDone' = (staleDone \/ ~fresh[t])
  /\ UNCHANGED <<arg, exists, cancelledF, fresh>>

\* `herd cancel t`: write cancelled; unlink .herd/active only if it names t
Cancel(p, t) ==
  /\ pc[p] = "idle" /\ exists[t]
  /\ cancelledF' = [cancelledF EXCEPT ![t] = TRUE]
  /\ active' = IF active = t THEN NoTask ELSE active
  /\ UNCHANGED <<exists, finished, fresh, pc, arg, doneOnCancelled, staleDone>>

\* `herd reopen t`: refused for a cancelled task or while another is active
Reopen(p, t) ==
  /\ pc[p] = "idle" /\ exists[t] /\ ~cancelledF[t]
  /\ ~(OtherActive /\ active /= t)
  /\ active' = t
  /\ finished' = [finished EXCEPT ![t] = FALSE]
  /\ UNCHANGED <<exists, cancelledF, fresh, pc, arg, doneOnCancelled, staleDone>>

Next ==
  \E p \in Procs :
    \/ \E t \in Tasks : InitCheck(p, t) \/ Verify(p, t) \/ DoneCheck(p, t) \/ Cancel(p, t) \/ Reopen(p, t)
    \/ InitWrite(p) \/ DoneWrite(p) \/ Edit(p)

Spec == Init /\ [][Next]_vars

----------------------------------------------------------------------------
\* Invariants

\* The guard protects a task only while .herd/active names it, so every open
\* task must be the active one.
GuardCoversOpenTask == \A t \in Tasks : Open(t) => active = t

\* One checkout holds at most one open task.
AtMostOneOpen == Cardinality({t \in Tasks : Open(t)}) <= 1

\* A cancelled task is never completed.
NoDoneOnCancelled == ~doneOnCancelled

\* evidence.md is written only while the evidence matches the tree.
NoStaleDone == ~staleDone
=============================================================================
