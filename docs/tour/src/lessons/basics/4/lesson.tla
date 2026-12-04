---- MODULE DieHard ----
EXTENDS Integers
VARIABLES small, big

Min(a, b) == IF a < b THEN a ELSE b
Init == small = 0 /\ big = 0
FillSmall == small' = 3 /\ UNCHANGED big
FillBig   == big' = 5 /\ UNCHANGED small
EmptySmall == small' = 0 /\ UNCHANGED big
EmptyBig   == big' = 0 /\ UNCHANGED small
SmallToBig == LET p == Min(small, 5 - big) IN small' = small - p /\ big' = big + p
BigToSmall == LET p == Min(big, 3 - small) IN big' = big - p /\ small' = small + p
Next == FillSmall \/ FillBig \/ EmptySmall \/ EmptyBig \/ SmallToBig \/ BigToSmall

TypeOK    == 0 <= small /\ small <= 3 /\ 0 <= big /\ big <= 5
NotSolved == big # 4
====