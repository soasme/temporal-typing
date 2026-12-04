---- MODULE Thermostat ----
EXTENDS Integers
VARIABLES target, current

Init == target = 20 /\ current = 20 /\ current \in 18..22
Warm == current < target /\ current' = current + 1 /\ UNCHANGED target
Cool == current > target /\ current' = current - 1 /\ UNCHANGED target
Next == Warm \/ Cool
Spec == Init /\ [][Next]_<<target, current>>

Comfortable == 18 <= current /\ current <= 22
====