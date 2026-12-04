---- MODULE Worker ----
VARIABLES status, priority

Init == status = "idle" /\ priority = NULL
Start(p) == status = "idle" /\ p \in 1..3 /\ status' = "running" /\ priority' = p
Finish   == status = "running" /\ status' = "idle" /\ priority' = NULL
Next == (\E p \in 1..3 : Start(p)) \/ Finish

Valid == status = "idle" \/ priority # NULL
====