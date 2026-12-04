---- MODULE Cluster ----
CONSTANT nodes
VARIABLE ready

Init == ready = {}
Join(n) == n \notin ready /\ ready' = ready \cup {n}
Next == \E n \in nodes : Join(n)

\* full_model: 2^3 = 8 states
\* safety_model (SYMMETRY Permutations(nodes)): 4 states (sizes 0, 1, 2, 3)
====