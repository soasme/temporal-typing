---- MODULE Countdown ----
EXTENDS Integers
VARIABLE n

Init == n = 3
Step == n > 0 /\ n' = n - 1
Next == Step
Spec == Init /\ [][Next]_n

StrictlyPositive == n > 0  \* Violated at n = 0!
====