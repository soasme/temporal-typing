---- MODULE Semaphore ----
EXTENDS Integers
CONSTANT capacity
VARIABLE available

ASSUME capacity > 0
Init == available = capacity
Acquire == available > 0 /\ available' = available - 1
Release == available < capacity /\ available' = available + 1
Next == Acquire \/ Release

\* Conformance checks body transition == Action /\ Ensures(result)
Bounded == 0 <= available /\ available <= capacity
====