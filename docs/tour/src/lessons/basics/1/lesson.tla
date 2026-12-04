---- MODULE Counter ----
EXTENDS Integers
VARIABLE x

Init == x = 0
Increment == x < 10 /\ x' = x + 1
Reset == x' = 0
Next == Increment \/ Reset
Spec == Init /\ [][Next]_x

Bounded == 0 <= x /\ x <= 10
====