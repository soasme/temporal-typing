---- MODULE Mutex ----
CONSTANT procs
VARIABLES holder, waiting
vars == <<holder, waiting>>

Fair == \A p \in procs : SF_vars(Acquire(p)) /\ WF_vars(Release(p))
Spec == Init /\ [][Next]_vars /\ Fair

StarvationFree == \A p \in procs : (p \in waiting) ~> (holder = p)
====