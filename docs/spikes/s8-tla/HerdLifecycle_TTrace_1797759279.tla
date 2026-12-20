---- MODULE HerdLifecycle_TTrace_1797759279 ----
EXTENDS Sequences, TLCExt, HerdLifecycle_TEConstants, Toolbox, Naturals, TLC, HerdLifecycle

_expression ==
    LET HerdLifecycle_TEExpression == INSTANCE HerdLifecycle_TEExpression
    IN HerdLifecycle_TEExpression!expression
----

_trace ==
    LET HerdLifecycle_TETrace == INSTANCE HerdLifecycle_TETrace
    IN HerdLifecycle_TETrace!trace
----

_inv ==
    ~(
        TLCGet("level") = Len(_TETrace)
        /\
        pc = ((p1 :> "idle" @@ p2 :> "idle"))
        /\
        staleDone = (FALSE)
        /\
        arg = ((p1 :> a @@ p2 :> none))
        /\
        cancelledF = ((a :> FALSE @@ b :> FALSE))
        /\
        exists = ((a :> TRUE @@ b :> TRUE))
        /\
        active = (none)
        /\
        finished = ((a :> TRUE @@ b :> FALSE))
        /\
        fresh = ((a :> TRUE @@ b :> FALSE))
        /\
        doneOnCancelled = (FALSE)
    )
----

_init ==
    /\ cancelledF = _TETrace[1].cancelledF
    /\ arg = _TETrace[1].arg
    /\ exists = _TETrace[1].exists
    /\ active = _TETrace[1].active
    /\ staleDone = _TETrace[1].staleDone
    /\ fresh = _TETrace[1].fresh
    /\ doneOnCancelled = _TETrace[1].doneOnCancelled
    /\ pc = _TETrace[1].pc
    /\ finished = _TETrace[1].finished
----

_next ==
    /\ \E i,j \in DOMAIN _TETrace:
        /\ \/ /\ j = i + 1
              /\ i = TLCGet("level")
        /\ cancelledF  = _TETrace[i].cancelledF
        /\ cancelledF' = _TETrace[j].cancelledF
        /\ arg  = _TETrace[i].arg
        /\ arg' = _TETrace[j].arg
        /\ exists  = _TETrace[i].exists
        /\ exists' = _TETrace[j].exists
        /\ active  = _TETrace[i].active
        /\ active' = _TETrace[j].active
        /\ staleDone  = _TETrace[i].staleDone
        /\ staleDone' = _TETrace[j].staleDone
        /\ fresh  = _TETrace[i].fresh
        /\ fresh' = _TETrace[j].fresh
        /\ doneOnCancelled  = _TETrace[i].doneOnCancelled
        /\ doneOnCancelled' = _TETrace[j].doneOnCancelled
        /\ pc  = _TETrace[i].pc
        /\ pc' = _TETrace[j].pc
        /\ finished  = _TETrace[i].finished
        /\ finished' = _TETrace[j].finished

\* Uncomment the ASSUME below to write the states of the error trace
\* to the given file in Json format. Note that you can pass any tuple
\* to `JsonSerialize`. For example, a sub-sequence of _TETrace.
    \* ASSUME
    \*     LET J == INSTANCE Json
    \*         IN J!JsonSerialize("HerdLifecycle_TTrace_1797759279.json", _TETrace)

=============================================================================

 Note that you can extract this module `HerdLifecycle_TEExpression`
  to a dedicated file to reuse `expression` (the module in the 
  dedicated `HerdLifecycle_TEExpression.tla` file takes precedence 
  over the module `HerdLifecycle_TEExpression` below).

---- MODULE HerdLifecycle_TEExpression ----
EXTENDS Sequences, TLCExt, HerdLifecycle_TEConstants, Toolbox, Naturals, TLC, HerdLifecycle

expression == 
    [
        \* To hide variables of the `HerdLifecycle` spec from the error trace,
        \* remove the variables below.  The trace will be written in the order
        \* of the fields of this record.
        cancelledF |-> cancelledF
        ,arg |-> arg
        ,exists |-> exists
        ,active |-> active
        ,staleDone |-> staleDone
        ,fresh |-> fresh
        ,doneOnCancelled |-> doneOnCancelled
        ,pc |-> pc
        ,finished |-> finished
        
        \* Put additional constant-, state-, and action-level expressions here:
        \* ,_stateNumber |-> _TEPosition
        \* ,_cancelledFUnchanged |-> cancelledF = cancelledF'
        
        \* Format the `cancelledF` variable as Json value.
        \* ,_cancelledFJson |->
        \*     LET J == INSTANCE Json
        \*     IN J!ToJson(cancelledF)
        
        \* Lastly, you may build expressions over arbitrary sets of states by
        \* leveraging the _TETrace operator.  For example, this is how to
        \* count the number of times a spec variable changed up to the current
        \* state in the trace.
        \* ,_cancelledFModCount |->
        \*     LET F[s \in DOMAIN _TETrace] ==
        \*         IF s = 1 THEN 0
        \*         ELSE IF _TETrace[s].cancelledF # _TETrace[s-1].cancelledF
        \*             THEN 1 + F[s-1] ELSE F[s-1]
        \*     IN F[_TEPosition - 1]
    ]

=============================================================================



Parsing and semantic processing can take forever if the trace below is long.
 In this case, it is advised to uncomment the module below to deserialize the
 trace from a generated binary file.

\*
\*---- MODULE HerdLifecycle_TETrace ----
\*EXTENDS IOUtils, HerdLifecycle_TEConstants, TLC, HerdLifecycle
\*
\*trace == IODeserialize("HerdLifecycle_TTrace_1797759279.bin", TRUE)
\*
\*=============================================================================
\*

---- MODULE HerdLifecycle_TETrace ----
EXTENDS HerdLifecycle_TEConstants, TLC, HerdLifecycle

trace == 
    <<
    ([pc |-> (p1 :> "idle" @@ p2 :> "idle"),staleDone |-> FALSE,arg |-> (p1 :> none @@ p2 :> none),cancelledF |-> (a :> FALSE @@ b :> FALSE),exists |-> (a :> FALSE @@ b :> FALSE),active |-> none,finished |-> (a :> FALSE @@ b :> FALSE),fresh |-> (a :> FALSE @@ b :> FALSE),doneOnCancelled |-> FALSE]),
    ([pc |-> (p1 :> "idle" @@ p2 :> "idle"),staleDone |-> FALSE,arg |-> (p1 :> none @@ p2 :> none),cancelledF |-> (a :> FALSE @@ b :> FALSE),exists |-> (a :> TRUE @@ b :> FALSE),active |-> a,finished |-> (a :> FALSE @@ b :> FALSE),fresh |-> (a :> FALSE @@ b :> FALSE),doneOnCancelled |-> FALSE]),
    ([pc |-> (p1 :> "idle" @@ p2 :> "idle"),staleDone |-> FALSE,arg |-> (p1 :> none @@ p2 :> none),cancelledF |-> (a :> FALSE @@ b :> FALSE),exists |-> (a :> TRUE @@ b :> FALSE),active |-> a,finished |-> (a :> FALSE @@ b :> FALSE),fresh |-> (a :> TRUE @@ b :> FALSE),doneOnCancelled |-> FALSE]),
    ([pc |-> (p1 :> "done2" @@ p2 :> "idle"),staleDone |-> FALSE,arg |-> (p1 :> a @@ p2 :> none),cancelledF |-> (a :> FALSE @@ b :> FALSE),exists |-> (a :> TRUE @@ b :> FALSE),active |-> a,finished |-> (a :> FALSE @@ b :> FALSE),fresh |-> (a :> TRUE @@ b :> FALSE),doneOnCancelled |-> FALSE]),
    ([pc |-> (p1 :> "idle" @@ p2 :> "idle"),staleDone |-> FALSE,arg |-> (p1 :> a @@ p2 :> none),cancelledF |-> (a :> FALSE @@ b :> FALSE),exists |-> (a :> TRUE @@ b :> FALSE),active |-> none,finished |-> (a :> TRUE @@ b :> FALSE),fresh |-> (a :> TRUE @@ b :> FALSE),doneOnCancelled |-> FALSE]),
    ([pc |-> (p1 :> "done2" @@ p2 :> "idle"),staleDone |-> FALSE,arg |-> (p1 :> a @@ p2 :> none),cancelledF |-> (a :> FALSE @@ b :> FALSE),exists |-> (a :> TRUE @@ b :> FALSE),active |-> none,finished |-> (a :> TRUE @@ b :> FALSE),fresh |-> (a :> TRUE @@ b :> FALSE),doneOnCancelled |-> FALSE]),
    ([pc |-> (p1 :> "done2" @@ p2 :> "idle"),staleDone |-> FALSE,arg |-> (p1 :> a @@ p2 :> none),cancelledF |-> (a :> FALSE @@ b :> FALSE),exists |-> (a :> TRUE @@ b :> TRUE),active |-> b,finished |-> (a :> TRUE @@ b :> FALSE),fresh |-> (a :> TRUE @@ b :> FALSE),doneOnCancelled |-> FALSE]),
    ([pc |-> (p1 :> "idle" @@ p2 :> "idle"),staleDone |-> FALSE,arg |-> (p1 :> a @@ p2 :> none),cancelledF |-> (a :> FALSE @@ b :> FALSE),exists |-> (a :> TRUE @@ b :> TRUE),active |-> none,finished |-> (a :> TRUE @@ b :> FALSE),fresh |-> (a :> TRUE @@ b :> FALSE),doneOnCancelled |-> FALSE])
    >>
----


=============================================================================

---- MODULE HerdLifecycle_TEConstants ----
EXTENDS HerdLifecycle

CONSTANTS p1, p2, a, b, none

=============================================================================

---- CONFIG HerdLifecycle_TTrace_1797759279 ----
CONSTANTS
    Procs = { p1 , p2 }
    Tasks = { a , b }
    NoTask = none
    FIX_DONE_CANCELLED = TRUE
    FIX_ACTIVE_CLEAR = FALSE
    FIX_INIT_LOCK = TRUE
    FIX_DONE_RECHECK = TRUE
    a = a
    p2 = p2
    p1 = p1
    none = none
    b = b

INVARIANT
    _inv

CHECK_DEADLOCK
    \* CHECK_DEADLOCK off because of PROPERTY or INVARIANT above.
    FALSE

INIT
    _init

NEXT
    _next

CONSTANT
    _TETrace <- _trace

ALIAS
    _expression
=============================================================================
\* Generated on Sun Dec 20 09:34:40 UTC 2026