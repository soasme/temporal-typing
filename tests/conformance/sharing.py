"""A value held twice: Python holds one list, set or dict under two names, where a checker holds two copies."""

from dataclasses import dataclass, field
from typing import Annotated

from temporal_typing import Action, State, spec


@spec()
@dataclass
class Shares:
    xs: State[list[int]] = field(default_factory=list)
    ys: State[list[int]] = field(default_factory=list)
    zs: State[list[int]] = field(default_factory=list)
    rows: State[list[list[int]]] = field(default_factory=list)
    grid: State[list[list[int]]] = field(default_factory=list)
    seen: State[set[int]] = field(default_factory=set)
    table: State[dict[int, list[int]]] = field(default_factory=dict)
    last: State[int] = 0
    size: State[int] = 0

    def grow(self) -> Annotated[None, Action()]:
        self.xs.append(1)

    def fills_rows(self) -> Annotated[None, Action()]:
        self.rows.append([1])

    def holds_a_field(self) -> Annotated[None, Action()]:
        self.ys = self.xs  # E: unsupported

    def holds_it_by_a_local(self) -> Annotated[None, Action()]:
        mine = self.xs
        self.ys = mine  # E: unsupported

    def holds_one_of_two(self, flag: bool) -> Annotated[None, Action()]:
        self.ys = self.xs if flag else self.zs  # E: unsupported

    def holds_it_in_a_literal(self) -> Annotated[None, Action()]:
        self.rows = [self.xs]  # E: unsupported

    def holds_it_in_a_dict(self) -> Annotated[None, Action()]:
        self.table[1] = self.xs  # E: unsupported

    def puts_it_in_a_list(self) -> Annotated[None, Action()]:
        self.rows.append(self.xs)  # E: unsupported

    def holds_an_element(self) -> Annotated[None, Action()]:
        self.ys = self.rows[0]  # E: unsupported

    def holds_what_a_call_gives(self) -> Annotated[None, Action()]:
        self.ys = self.view()  # E: unsupported

    def holds_a_param_twice(self, v: list[int]) -> Annotated[None, Action()]:
        self.xs = v
        self.ys = v  # E: unsupported

    def holds_a_local_it_changes_after(self) -> Annotated[None, Action()]:
        fresh = [1]
        self.ys = fresh
        fresh.append(2)  # E: unsupported

    def holds_a_local_in_a_loop(self) -> Annotated[None, Action()]:
        acc = [0]
        for i in range(2):
            acc.append(i)  # E: unsupported
            self.zs = acc

    def changes_what_it_iterates(self) -> Annotated[None, Action()]:
        for x in self.xs:  # E: unsupported
            self.xs.append(x)

    def holds_a_copy_of_its_parts(self) -> Annotated[None, Action()]:
        self.grid = self.rows[:]  # E: unsupported

    def holds_it_in_a_local_literal(self) -> Annotated[None, Action()]:
        mine = [self.xs]
        mine[0].append(1)  # E: unsupported

    def changes_it_while_a_local_holds_it(self) -> Annotated[None, Action()]:
        mine = self.ys
        self.ys.append(7)  # E: unsupported
        self.zs = list(mine)

    def holds_it_by_extend(self) -> Annotated[None, Action()]:
        self.rows.extend([self.xs])  # E: unsupported

    def holds_it_by_update(self) -> Annotated[None, Action()]:
        self.table.update({1: self.xs})  # E: unsupported

    def holds_it_in_a_sum(self) -> Annotated[None, Action()]:
        self.rows = self.rows + [self.xs]  # E: unsupported

    def holds_it_in_a_repeat(self) -> Annotated[None, Action()]:
        self.rows = [self.xs] * 2  # E: unsupported

    def holds_it_in_a_spread(self) -> Annotated[None, Action()]:
        self.rows = [*self.rows, self.xs]  # E: unsupported

    def holds_an_element_by_a_comprehension(self) -> Annotated[None, Action()]:
        self.ys = [r for r in self.rows][0]  # E: unsupported

    def holds_only_values(self) -> Annotated[None, Action()]:
        self.xs.extend(self.ys)
        self.ys = [self.last + 1]
        self.zs = self.xs + self.ys

    def holds_a_copy_of_a_param(self, v: list[int]) -> Annotated[None, Action()]:
        self.xs = list(v)
        self.xs.append(1)
        self.ys = v.copy()
        self.ys.append(2)
        self.rows.append(list(v))
        self.rows[-1].append(3)

    def holds_a_copy_of_a_list_of_lists(self, v: list[list[int]]) -> Annotated[None, Action()]:
        self.grid = list(v)
        self.grid.append([1])
        self.grid = v[:]
        self.grid[0] = [2]
        self.grid = [list(r) for r in v]

    def changes_an_inner_list_of_a_copy_of_a_param(self, v: list[list[int]]) -> Annotated[None, Action()]:
        mine = list(v)
        mine[0].append(1)  # E: unsupported

    def changes_an_inner_list_of_what_it_gathers_from_a_param(self, v: list[list[int]]) -> Annotated[None, Action()]:
        gathered = []
        gathered.extend(v)
        gathered[0].append(1)  # E: unsupported

    def changes_an_inner_list_of_what_it_puts_of_a_param(self, v: dict[int, list[int]]) -> Annotated[None, Action()]:
        kept = {}
        kept[0] = v[0]
        kept[0].append(1)  # E: unsupported

    def changes_an_inner_list_of_a_copy_of_a_param_in_place(self, v: list[list[int]]) -> Annotated[None, Action()]:
        mine = list(v)
        mine[0] += [2]  # E: unsupported

    def changes_a_copy_of_the_lists_of_a_param(self, v: list[list[int]]) -> Annotated[None, Action()]:
        mine = [list(r) for r in v]
        mine[0].append(1)
        mine = list(v)
        mine.append([2])
        mine[0] = [3]

    def holds_a_copy_of_a_field_and_changes_the_field(self) -> Annotated[None, Action()]:
        mine = list(self.rows)
        self.rows.append([2])
        mine.append([3])

    def holds_the_inner_lists_of_a_copy(self, v: dict[int, list[int]]) -> Annotated[None, Action()]:
        self.table = dict(v)
        self.table[0].append(1)  # E: unsupported

    def view(self) -> list[int]:
        return self.xs

    # what is read, held once or copied
    def copies(self) -> Annotated[None, Action()]:
        self.ys = list(self.xs)
        self.zs = self.xs[:]
        self.seen = set(self.xs)
        self.rows = [list(self.xs)]
        self.table[1] = sorted(self.xs)

    def holds_values(self) -> Annotated[None, Action()]:
        self.last = self.xs[-1]
        self.size = len(self.xs)
        self.xs.append(self.last)
        self.seen.add(self.xs[0])
        self.table[self.last] = [self.size]

    def holds_a_fresh_local(self) -> Annotated[None, Action()]:
        fresh = [1]
        fresh.append(2)
        self.zs = fresh

    def holds_a_param(self, v: list[int]) -> Annotated[None, Action()]:
        self.zs = v

    def swaps(self) -> Annotated[None, Action()]:
        self.xs, self.ys = self.ys, self.xs

    def iterates_a_copy(self) -> Annotated[None, Action()]:
        for x in list(self.xs):
            self.xs.append(x)

    def changes_elements_of_what_it_iterates_by_key(self) -> Annotated[None, Action()]:
        for k in self.table:
            self.table[k] = []
