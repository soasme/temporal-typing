---- MODULE WaterTank ----
EXTENDS Integers
VARIABLES level, valve_open

Init == level = 0 /\ valve_open = FALSE
OpenValve  == ~valve_open /\ valve_open' = TRUE /\ UNCHANGED level
CloseValve == valve_open /\ valve_open' = FALSE /\ UNCHANGED level
Fill       == valve_open /\ level < 5 /\ level' = level + 1 /\ UNCHANGED valve_open
Drain      == level > 0 /\ level' = level - 1 /\ UNCHANGED valve_open
Next == OpenValve \/ CloseValve \/ Fill \/ Drain
Spec == Init /\ [][Next]_<<level, valve_open>>

WithinCapacity == 0 <= level /\ level <= 5
====