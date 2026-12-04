---- MODULE Lamp ----
VARIABLE on

Init == on = FALSE
Toggle == on' = ~on
Next == Toggle
Spec == Init /\ [][Next]_on

Valid == on \in {TRUE, FALSE}
====