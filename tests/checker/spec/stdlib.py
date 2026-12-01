"""Equivalent Python tests for manyan/tests/spec/stdlib.

Covers Integers (integer_ops), Sequences (sequence_ops, sequence_sets),
FiniteSets (finiteset_ops), Folds (folds), and UndirectedGraphs / graph_paths
expressed with Python types and Pure operators.

Expected:
    integer_ops_pass: PASS
    sequence_ops_pass: PASS
    finiteset_ops_pass: PASS
    folds_pass: PASS
    graph_paths_pass: PASS
"""

from dataclasses import dataclass
from typing import Annotated

from temporal_typing import Action, Init, Invariant, Model, Pure, State, spec


# -- integer_ops ------------------------------------------------------------


@spec(
    int_ok=Invariant(
        lambda s: (abs(-5) == 5)
        and (abs(0) == 0)
        and (min(3, -1, 2) == -1)
        and (max(3, -1, 2) == 3)
        and (sum((1, 2, 3, 4)) == 10)
        and ((-7) // 3 == -3)
        and ((-7) % 3 == 2)
        and (7 // (-3) == -3)
        and (7 % (-3) == -2)
        and (2**0 == 1)
        and (0**0 == 1)
        and (s.n >= -2 and s.n <= 2)
    ),
)
@dataclass
class IntegerOps:
    n: State[int] = -2

    def step(self) -> Annotated[None, Action()]:
        self.n = self.n + 1 if self.n < 2 else -2


integer_ops_pass = Model(IntegerOps)


# -- sequence_ops -----------------------------------------------------------


@spec(
    seq_ok=Invariant(
        lambda s: (len((10, 20, 30)) == 3)
        and ((10, 20, 30)[0] == 10)
        and ((10, 20, 30)[1:] == (20, 30))
        and ((1, 2) + (3, 4) == (1, 2, 3, 4))
        and ((1, 2, 3, 2).count(2) == 2)
        and ((10, 20, 30).index(20) == 1)
        and (tuple(reversed((1, 2, 3))) == (3, 2, 1))
        and (sorted([3, 1, 2]) == [1, 2, 3])
        and (tuple(enumerate((10, 20))) == ((0, 10), (1, 20)))
        and (tuple(zip((1, 2), (10, 20))) == ((1, 10), (2, 20)))
        and (tuple(x for x in (1, 2, 3, 4) if x % 2 == 0) == (2, 4))
        and (len(s.seq) <= 3)
    ),
)
@dataclass
class SequenceOps:
    seq: State[tuple[int, ...]] = ()

    def push(self) -> Annotated[None, Action()]:
        if len(self.seq) < 3:
            self.seq = self.seq + (len(self.seq) + 1,)
        else:
            self.seq = self.seq[1:]


sequence_ops_pass = Model(SequenceOps)


# -- finiteset_ops ----------------------------------------------------------


@spec(
    fs_ok=Invariant(
        lambda s: (len(frozenset()) == 0)
        and (len(frozenset({1, 2, 3})) == 3)
        and (frozenset({1, 2}).union(frozenset({2, 3})) == frozenset({1, 2, 3}))
        and (frozenset({1, 2}).intersection(frozenset({2, 3})) == frozenset({2}))
        and (frozenset({1, 2, 3}).difference(frozenset({2})) == frozenset({1, 3}))
        and (frozenset({1, 2}).symmetric_difference(frozenset({2, 3})) == frozenset({1, 3}))
        and (frozenset({1}).issubset(frozenset({1, 2})))
        and (frozenset({1, 2}).issuperset(frozenset({1})))
        and (frozenset({1}).isdisjoint(frozenset({2, 3})))
        and (not frozenset({1, 2}).isdisjoint(frozenset({2, 3})))
        and (s.items <= frozenset({1, 2, 3}))
    ),
)
@dataclass
class FiniteSetOps:
    items: State[frozenset[int]] = frozenset({1})

    def step(self) -> Annotated[None, Action()]:
        if len(self.items) < 3:
            self.items = self.items | frozenset({len(self.items) + 1})
        else:
            self.items = frozenset({1})


finiteset_ops_pass = Model(FiniteSetOps)


# -- folds ------------------------------------------------------------------


def fold_sum(xs: tuple[int, ...]) -> Pure[int]:
    acc = 0
    for x in xs:
        acc += x
    return acc


def fold_prefix_max(xs: tuple[int, ...]) -> Pure[tuple[int, ...]]:
    out: list[int] = []
    cur = 0
    for x in xs:
        if x > cur:
            cur = x
        out.append(cur)
    return tuple(out)


@spec(
    fold_ok=Invariant(
        lambda s: fold_sum(s.xs) == sum(s.xs)
        and fold_prefix_max((1, 3, 2, 5)) == (1, 3, 3, 5)
    ),
)
@dataclass
class FoldsSpec:
    xs: State[tuple[int, ...]] = (1, 2)

    def grow(self) -> Annotated[None, Action()]:
        if len(self.xs) < 4:
            self.xs = self.xs + (len(self.xs) + 1,)
        else:
            self.xs = (1, 2)


folds_pass = Model(FoldsSpec)


# -- graph_paths / undirected_graphs ----------------------------------------


def reachable(adj: dict[int, frozenset[int]], start: int) -> Pure[frozenset[int]]:
    seen = {start}
    changed = True
    while changed:
        changed = False
        for u in sorted(seen):
            for v in sorted(adj[u]):
                if v not in seen:
                    seen.add(v)
                    changed = True
    return frozenset(seen)


@spec(
    init=Init(
        lambda s: s.adj == {1: frozenset({2}), 2: frozenset({1, 3}), 3: frozenset({2}), 4: frozenset()}
        and s.node == 1
    ),
    connected_ok=Invariant(
        lambda s: reachable(s.adj, 1) == frozenset({1, 2, 3})
        and (4 not in reachable(s.adj, 1))
        and (s.node in reachable(s.adj, 1))
    ),
)
@dataclass
class GraphPathsSpec:
    adj: State[dict[int, frozenset[int]]]
    node: State[int]

    def walk(self, nxt: int) -> Annotated[None, Action()]:
        if nxt not in self.adj[self.node]:
            raise ValueError("no edge")
        self.node = nxt


graph_paths_pass = Model(GraphPathsSpec, domains={int: [1, 2, 3, 4]})
