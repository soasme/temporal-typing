from typing import Annotated, Protocol

from temporal_typing import (
    Action,
    Constant,
    Fairness,
    Init,
    Invariant,
    Model,
    ModelValue,
    Property,
    Requires,
    State,
    Symmetry,
    leads_to,
    prime,
    spec,
    weak_fairness,
)


class Node(ModelValue):
    pass


@spec(
    init=Init(lambda s: s.ready == frozenset()),
    subset=Invariant(lambda s: s.ready <= s.nodes),
    fair=Fairness(lambda s: all(weak_fairness(s.join(n)) for n in s.nodes)),
    all_join=Property(lambda s: leads_to(len(s.ready) == 0, s.ready == s.nodes)),
)
class Cluster(Protocol):
    nodes: Constant[frozenset[Node]]
    ready: State[frozenset[Node]]

    def join(self, n: Node) -> Annotated[
        None,
        Requires(lambda s, n: n not in s.ready),
        Action(lambda s, n: prime(s.ready) == s.ready | {n}),
    ]: ...


NODES = frozenset({Node("n1"), Node("n2"), Node("n3")})

full_model = Model(Cluster, constants={"nodes": NODES}, domains={Node: NODES}, check_deadlock=False)
safety_model = Model(
    Cluster,
    constants={"nodes": Symmetry(NODES)},
    domains={Node: NODES},
    properties=(),
    check_deadlock=False,
)
