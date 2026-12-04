---- MODULE BankAccount ----
EXTENDS Integers, Sequences
CONSTANTS owner, credit_limit
VARIABLES balance, ledger

ASSUME owner # "" /\ credit_limit >= 0
Available == balance + credit_limit
Init == balance = 0 /\ ledger = <<>>

Deposit(a)  == balance' = balance + a /\ ledger' = Append(ledger, a)
Withdraw(a) == a <= Available /\ balance' = balance - a /\ ledger' = Append(ledger, -a)

WithinLimit      == balance >= -credit_limit
LedgerAppendOnly == [][SubSeq(ledger', 1, Len(ledger)) = ledger]_<<balance, ledger>>
====