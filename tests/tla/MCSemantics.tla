---------------------------- MODULE MCSemantics ----------------------------
(* Every abstract model of three states whose each state has at most two
   steps, from the initial states, invariants, constraints and covers
   below: Search gives each its Meaning. *)
EXTENDS Semantics

S == 0..2
Outs == {o \in SUBSET (S \cup {Raise, Fail}) : Cardinality(o) <= 2}
Models == [S : {S}, init : {{}, {0}, {0, 1}}, out : [S -> Outs],
           inv : {S, {1, 2}, {0, 2}, {0, 1}}, con : {S, {0, 1}, {0, 2}},
           cov : {S, {2}}, deadlock : BOOLEAN]

VARIABLE m
Init == m \in Models
Next == UNCHANGED m

Agrees == Search(m) = Meaning(m)
==============================================================================
