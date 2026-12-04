---- MODULE Counter ----
EXTENDS Integers
VARIABLE x

Init == x = 0
Increment == x < 5 /\ x' = x + 1
Decrement == x > 0 /\ x' = x - 1 /\ Assert(x' >= 0)
Next == Increment \/ Decrement
Spec == Init /\ [][Next]_x

Bounded == 0 <= x /\ x <= 5
====