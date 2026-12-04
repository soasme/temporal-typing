---- MODULE Contracts ----
EXTENDS Integers

ClampSpec(value, low, high, result) ==
    (low <= high) =>
        (low <= result /\ result <= high
         /\ (low <= value /\ value <= high => result = value))

SqrtSpec(n, result) ==
    (n >= 0) => (result >= 0 /\ result * result <= n /\ n < (result + 1) * (result + 1))
====