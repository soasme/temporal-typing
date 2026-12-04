---- MODULE MutexSafety ----
CONSTANT procs
VARIABLES holder, waiting

ASSUME procs # {}
Init == holder = NULL /\ waiting = {}
Request(p) == p \notin waiting /\ holder # p /\ waiting' = waiting \cup {p} /\ UNCHANGED holder
Acquire(p) == p \in waiting /\ holder = NULL /\ holder' = p /\ waiting' = waiting \ {p}
Release(p) == holder = p /\ holder' = NULL /\ UNCHANGED waiting
Next == \E p \in procs : Request(p) \/ Acquire(p) \/ Release(p)

NeverStuck == \E p \in procs : ENABLED Request(p) \/ ENABLED Acquire(p) \/ ENABLED Release(p)
====