---- MODULE FairSemaphore ----
EXTENDS Integers
CONSTANT capacity
VARIABLE available

ASSUME capacity > 0
Init == available = capacity
Acquire == available > 0 /\ available' = available - 1
Release == available < capacity /\ available' = available + 1
Next == Acquire \/ Release
Spec == Init /\ [][Next]_available /\ WF_available(Release)

Progress == (available = 0) ~> (available > 0)
====