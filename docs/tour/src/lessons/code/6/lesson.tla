---- MODULE Vault ----
EXTENDS Integers
CONSTANT capacity
VARIABLE balance

ASSUME capacity > 0
Init == balance = 0
Deposit(a)  == a > 0 /\ balance + a <= capacity /\ balance' = balance + a
Withdraw(a) == a > 0 /\ a <= balance /\ balance' = balance - a
Next == \E a \in 1..3 : Deposit(a) \/ Withdraw(a)

WithinCap == balance <= capacity /\ balance >= 0
====