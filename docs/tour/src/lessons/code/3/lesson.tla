---- MODULE Wallet ----
EXTENDS Integers
CONSTANT max_balance
VARIABLE balance

ASSUME max_balance > 0
Init == balance = 0
Deposit(amount) == amount > 0 /\ balance + amount <= max_balance /\ balance' = balance + amount
Spend(amount)   == amount > 0 /\ amount <= balance /\ balance' = balance - amount
Next == (\E a \in 1..3 : Deposit(a) \/ Spend(a))

BalanceNonNegative == balance >= 0
====