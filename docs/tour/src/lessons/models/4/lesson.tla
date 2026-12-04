---- MODULE FixedSpec ----
EXTENDS Integers
VARIABLE x

Init == x = 0
Step == x' = IF x < 5 THEN x + 1 ELSE x
Next == Step
Spec == Init /\ [][Next]_x

NonDecreasing == [][x' >= x]_x
====