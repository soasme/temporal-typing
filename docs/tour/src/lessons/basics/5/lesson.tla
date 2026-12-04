---- MODULE RateLimiter ----
EXTENDS Integers
CONSTANT limit
VARIABLE used

ASSUME limit > 0

Init == used = 0
Allow == used < limit /\ used' = used + 1
ResetWindow == used' = 0
Next == Allow \/ ResetWindow
Spec == Init /\ [][Next]_used

WithinLimit == 0 <= used /\ used <= limit
====