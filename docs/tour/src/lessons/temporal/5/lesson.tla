---- MODULE TwoPhaseCommit ----
CONSTANT rms
VARIABLES rm_state, tm_state, tm_prepared

Consistent ==
    ~(\E r1, r2 \in rms : rm_state[r1] = "committed" /\ rm_state[r2] = "aborted")

CommitRequiresAllPrepared ==
    tm_state = "committed" => \A r \in rms : rm_state[r] \in {"prepared", "committed"}

DecisionPropagates ==
    (tm_state = "committed") ~> (\A r \in rms : rm_state[r] = "committed")
====