---- MODULE Playground ----
EXTENDS Integers
VARIABLE count

Init == count = 0
Inc   == count < 10 /\ count' = count + 1
Reset == count' = 0
Next  == Inc \/ Reset
Spec  == Init /\ [][Next]_count

InBounds == 0 <= count /\ count <= 10
====