------------------------------ MODULE Semantics ------------------------------
(* The verdict semantics.md §5 and §9 give a model, as a breadth-first
   checker may first report it: Meaning, from the states' distances; and
   Search, the search tests/reference.py runs, round by round.

   A model here is abstract, a record:
     S        its states
     init     its initial states
     out[s]   the outcome of each step from s, one per action and arguments:
              a successor, Raise (the step is disabled: §5) or Fail (an
              assert, a runtime error, a body that breaks its frame)
     inv      the states where the invariants hold
     con      the states the state constraint keeps (§9: the search does
              not go past one it excludes, but checks it)
     cov      the states where the Cover holds (§9: some state reached
              must be one, decided once the search is complete)
     deadlock check_deadlock

   A verdict: <<"PASS", n>> with n states; <<"vacuous">>; or <<"FAIL", E>>,
   E the events a breadth-first checker may report first, each <<kind,
   length>>, length the states of its trace; a Cover's has none, 0. *)
EXTENDS Integers, FiniteSets

Raise == -1
Fail == -2

Succ(m, s) == m.out[s] \cap m.S
Min(xs) == CHOOSE x \in xs : \A y \in xs : x <= y

\* the states the search counts: within n steps of an initial state, each kept
RECURSIVE Within(_, _)
Within(m, n) ==
  IF n = 0 THEN m.init \cap m.con
  ELSE LET w == Within(m, n - 1) IN w \cup {t \in m.con : \E s \in w : t \in Succ(m, s)}
Reached(m) == Within(m, Cardinality(m.S))
Dist(m, s) == Min({n \in 0..Cardinality(m.S) : s \in Within(m, n)})

\* an event from a reached state s, found as s's successors are: <<kind,
\* length, round>>, the round Dist(s) + 1; an initial state's, round 0
Events(m) ==
  LET R == Reached(m) IN
  {<<"invariant", 1, 0>> : s \in m.init \ m.inv}
  \cup {<<"fail", Dist(m, s) + 1, Dist(m, s) + 1>> : s \in {x \in R : Fail \in m.out[x]}}
  \cup {<<"deadlock", Dist(m, s) + 1, Dist(m, s) + 1>> : s \in {x \in R : m.deadlock /\ m.out[x] \subseteq {Raise}}}
  \cup {<<"invariant", Dist(m, s) + 2, Dist(m, s) + 1>> : s \in {x \in R : Succ(m, x) \ m.inv # {}}}

\* with no other event, the Cover's verdict on the states reached
Covered(m, R) == IF R \cap m.cov = {} THEN <<"FAIL", {<<"cover", 0>>}>> ELSE <<"PASS", Cardinality(R)>>

Meaning(m) ==
  LET E == Events(m) IN
  IF E = {} THEN IF Reached(m) = {} THEN <<"vacuous">> ELSE Covered(m, Reached(m))
  ELSE LET f == Min({e[3] : e \in E}) IN <<"FAIL", {<<e[1], e[2]>> : e \in {x \in E : x[3] = f}}>>

\* tests/reference.py's Checker.check: seen, the states counted; frontier,
\* the round's; each round's events, or the next round
StepEvents(m, s, seen, depth) ==
  (IF Fail \in m.out[s] THEN {<<"fail", depth>>} ELSE {})
  \cup (IF m.deadlock /\ m.out[s] \subseteq {Raise} THEN {<<"deadlock", depth>>} ELSE {})
  \cup {<<"invariant", depth + 1>> : t \in {x \in Succ(m, s) \ seen : x \notin m.inv}}

RECURSIVE Rounds(_, _, _, _)
Rounds(m, seen, frontier, depth) ==
  IF frontier = {} THEN Covered(m, seen)
  ELSE
    LET E == UNION {StepEvents(m, s, seen, depth) : s \in frontier}
        new == {t \in UNION {Succ(m, s) : s \in frontier} : t \notin seen /\ t \in m.con}
    IN IF E # {} THEN <<"FAIL", E>> ELSE Rounds(m, seen \cup new, new, depth + 1)

Search(m) ==
  LET E == {<<"invariant", 1>> : s \in m.init \ m.inv}
      start == m.init \cap m.con
  IN IF E # {} THEN <<"FAIL", E>>
     ELSE IF start = {} THEN <<"vacuous">>
     ELSE Rounds(m, start, start, 1)
==============================================================================
