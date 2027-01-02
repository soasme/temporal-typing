"""Every form that puts a list, set or dict under a second name, or twice in one container, is refused where a body changes it in place.

Python's language reference gives the forms: a display (with * and **), a
comprehension, an operator (+ * | & -), a slice, an augmented assignment,
unpacking in an assignment, a loop or a comprehension, a conditional, a call
of a builtin that builds a container, and a list, set or dict method that
stores (append, insert, setdefault, add) or merges (extend, update). Each is
refused by the same rule, unless the value it holds is a copy: list(x), x[:],
a comprehension that copies each part.
"""

from dataclasses import dataclass, field
from typing import Annotated

from temporal_typing import Action, State, spec


@spec()
@dataclass
class Forms:
    xs: State[list[int]] = field(default_factory=list)
    ys: State[list[int]] = field(default_factory=list)
    rows: State[list[list[int]]] = field(default_factory=list)
    grid: State[list[list[int]]] = field(default_factory=list)
    table: State[dict[int, list[int]]] = field(default_factory=dict)
    seen: State[set[int]] = field(default_factory=set)
    size: State[int] = 0

    def changes_them_in_place(self) -> Annotated[None, Action()]:
        self.xs.append(1)
        self.ys.append(1)
        self.rows[0].append(1)
        self.grid[0].append(1)
        self.table[0].append(1)

    def extend_with_a_display(self) -> Annotated[None, Action()]:
        self.rows.extend([self.xs])  # E: unsupported

    def extend_with_a_field(self) -> Annotated[None, Action()]:
        self.grid.extend(self.rows)  # E: unsupported

    def extend_with_itself(self) -> Annotated[None, Action()]:
        self.rows.extend(self.rows)  # E: unsupported

    def extend_with_an_iterator(self) -> Annotated[None, Action()]:
        self.grid.extend(reversed(self.rows))  # E: unsupported

    def extend_with_a_slice(self) -> Annotated[None, Action()]:
        self.grid.extend(self.rows[1:])  # E: unsupported

    def extend_with_a_comprehension(self) -> Annotated[None, Action()]:
        self.grid.extend([r for r in self.rows])  # E: unsupported

    def extend_with_a_copy(self) -> Annotated[None, Action()]:
        self.grid.extend([list(r) for r in self.rows])

    def extend_with_numbers(self) -> Annotated[None, Action()]:
        self.xs.extend(self.ys)

    def update_with_a_display(self) -> Annotated[None, Action()]:
        self.table.update({1: self.xs})  # E: unsupported

    def update_with_a_field(self) -> Annotated[None, Action()]:
        self.table.update(self.table)  # E: unsupported

    def update_with_pairs(self) -> Annotated[None, Action()]:
        self.table.update([(1, self.xs)])  # E: unsupported

    def update_with_a_keyword(self) -> Annotated[None, Action()]:
        self.table.update(x=self.xs)  # E: unsupported

    def update_with_a_copy(self) -> Annotated[None, Action()]:
        self.table.update({1: list(self.xs)})

    def append_a_field(self) -> Annotated[None, Action()]:
        self.rows.append(self.xs)  # E: unsupported

    def append_an_element_of_itself(self) -> Annotated[None, Action()]:
        self.rows.append(self.rows[0])  # E: unsupported

    def append_a_copy(self) -> Annotated[None, Action()]:
        self.rows.append(list(self.xs))
        self.rows.append(self.xs[:])
        self.rows.append([*self.xs])

    def append_a_number(self) -> Annotated[None, Action()]:
        self.xs.append(self.xs[0])

    def insert_a_field(self) -> Annotated[None, Action()]:
        self.rows.insert(0, self.xs)  # E: unsupported

    def setdefault_a_field(self) -> Annotated[None, Action()]:
        self.table.setdefault(1, self.xs)  # E: unsupported

    def setdefault_a_copy(self) -> Annotated[None, Action()]:
        self.table.setdefault(1, [])

    def store_an_element(self) -> Annotated[None, Action()]:
        self.rows[0] = self.xs  # E: unsupported

    def store_an_element_of_itself(self) -> Annotated[None, Action()]:
        self.table[1] = self.table[0]  # E: unsupported

    def store_a_slice(self) -> Annotated[None, Action()]:
        self.rows[:] = [self.xs]  # E: unsupported

    def store_a_slice_of_itself(self) -> Annotated[None, Action()]:
        self.rows[1:] = self.rows  # E: unsupported

    def store_a_slice_of_numbers(self) -> Annotated[None, Action()]:
        self.xs[:1] = self.ys  # E: unsupported

    def add_lists(self) -> Annotated[None, Action()]:
        self.rows = self.rows + [self.xs]  # E: unsupported

    def add_a_list_to_itself(self) -> Annotated[None, Action()]:
        self.rows = self.rows + self.rows  # E: unsupported

    def add_copies(self) -> Annotated[None, Action()]:
        self.rows = self.rows + [list(self.xs)]
        self.grid = [list(r) for r in self.rows] + [[1]]

    def repeat(self) -> Annotated[None, Action()]:
        self.rows = [self.xs] * 2  # E: unsupported

    def repeat_a_display(self) -> Annotated[None, Action()]:
        self.rows = [[0]] * 2  # E: unsupported

    def repeat_a_field(self) -> Annotated[None, Action()]:
        self.rows = self.rows * 2  # E: unsupported

    def repeat_on_the_left(self) -> Annotated[None, Action()]:
        self.rows = 2 * self.rows  # E: unsupported

    def repeat_numbers(self) -> Annotated[None, Action()]:
        self.xs = [0] * 3
        self.xs = self.xs * 2

    def repeat_fresh(self) -> Annotated[None, Action()]:
        self.rows = [[0] for _ in range(2)]

    def merge_dicts(self) -> Annotated[None, Action()]:
        self.table = self.table | {1: self.xs}  # E: unsupported

    def merge_a_dict_with_itself(self) -> Annotated[None, Action()]:
        self.table = self.table | self.table  # E: unsupported

    def merge_with_a_spread(self) -> Annotated[None, Action()]:
        self.table = {**self.table, 1: self.xs}  # E: unsupported

    def spread_a_dict_twice(self) -> Annotated[None, Action()]:
        self.table = {**self.table, **self.table}  # E: unsupported

    def spread_a_list(self) -> Annotated[None, Action()]:
        self.grid = [*self.rows]  # E: unsupported

    def spread_a_list_twice(self) -> Annotated[None, Action()]:
        self.rows = [*self.rows, *self.rows]  # E: unsupported

    def spread_numbers(self) -> Annotated[None, Action()]:
        self.xs = [*self.ys, *self.ys]

    def union_in_place(self) -> Annotated[None, Action()]:
        self.table |= {1: self.xs}  # E: unsupported

    def concatenate_in_place(self) -> Annotated[None, Action()]:
        self.rows += [self.xs]  # E: unsupported

    def concatenate_itself_in_place(self) -> Annotated[None, Action()]:
        self.rows += self.rows  # E: unsupported

    def repeat_in_place(self) -> Annotated[None, Action()]:
        self.rows *= 2  # E: unsupported

    def concatenate_numbers_in_place(self) -> Annotated[None, Action()]:
        self.xs += self.ys
        self.xs *= 2

    def display_holds_a_field_twice(self) -> Annotated[None, Action()]:
        self.rows = [self.xs, self.xs]  # E: unsupported

    def tuple_holds_a_field(self) -> Annotated[None, Action()]:
        self.rows = list((self.xs, self.ys))  # E: unsupported

    def set_of_tuples(self) -> Annotated[None, Action()]:
        self.seen = {len(self.xs)}

    def display_holds_a_local_twice(self) -> Annotated[None, Action()]:
        mine = [1]
        self.rows = [mine, mine]  # E: unsupported

    def dict_display(self) -> Annotated[None, Action()]:
        self.table = {1: self.xs}  # E: unsupported

    def dict_display_twice(self) -> Annotated[None, Action()]:
        self.table = {1: self.ys, 2: self.ys}  # E: unsupported

    def list_comprehension_over_a_field(self) -> Annotated[None, Action()]:
        self.grid = [r for r in self.rows]  # E: unsupported

    def list_comprehension_of_a_field(self) -> Annotated[None, Action()]:
        self.rows = [self.xs for _ in range(2)]  # E: unsupported

    def list_comprehension_of_a_local(self) -> Annotated[None, Action()]:
        mine = [1]
        self.rows = [mine for _ in range(2)]  # E: unsupported

    def comprehension_indexed(self) -> Annotated[None, Action()]:
        self.ys = [r for r in self.rows][0]  # E: unsupported

    def comprehension_over_a_display(self) -> Annotated[None, Action()]:
        self.rows = [v for v in [self.xs, self.ys]]  # E: unsupported

    def set_comprehension(self) -> Annotated[None, Action()]:
        self.seen = {len(r) for r in self.rows}

    def dict_comprehension_over_items(self) -> Annotated[None, Action()]:
        self.table = {k: v for k, v in self.table.items()}

    def dict_comprehension_of_a_field(self) -> Annotated[None, Action()]:
        self.table = {k: self.xs for k in range(2)}  # E: unsupported

    def dict_comprehension_of_copies(self) -> Annotated[None, Action()]:
        self.table = {k: list(v) for k, v in self.table.items()}

    def dict_comprehension_over_keys(self) -> Annotated[None, Action()]:
        self.table = {k: [k] for k in self.table}

    def generator_into_a_list(self) -> Annotated[None, Action()]:
        self.grid = list(r for r in self.rows)  # E: unsupported

    def comprehension_of_copies(self) -> Annotated[None, Action()]:
        self.grid = [list(r) for r in self.rows]
        self.grid = [r[:] for r in self.rows]

    def comprehension_of_numbers(self) -> Annotated[None, Action()]:
        self.xs = [v for v in self.ys]
        self.xs = [v + 1 for v in self.xs]

    def slice(self) -> Annotated[None, Action()]:
        self.grid = self.rows[:]  # E: unsupported

    def slice_with_a_step(self) -> Annotated[None, Action()]:
        self.grid = self.rows[::-1]  # E: unsupported

    def slice_of_numbers(self) -> Annotated[None, Action()]:
        self.ys = self.xs[::-1]
        self.ys = self.xs[1:]

    def list_call(self) -> Annotated[None, Action()]:
        self.grid = list(self.rows)  # E: unsupported

    def tuple_call(self) -> Annotated[None, Action()]:
        self.grid = list(tuple(self.rows))  # E: unsupported

    def sorted_call(self) -> Annotated[None, Action()]:
        self.grid = sorted(self.rows)  # E: unsupported

    def reversed_call(self) -> Annotated[None, Action()]:
        self.grid = list(reversed(self.rows))  # E: unsupported

    def enumerate_call(self) -> Annotated[None, Action()]:
        self.ys = list(enumerate(self.rows))[0][1]  # E: unsupported

    def zip_call(self) -> Annotated[None, Action()]:
        self.grid = [a for a, b in zip(self.rows, self.grid)]  # E: unsupported

    def zip_call_twice(self) -> Annotated[None, Action()]:
        self.grid = [a for a, b in zip(self.rows, self.rows)]  # E: unsupported

    def min_call(self) -> Annotated[None, Action()]:
        self.ys = min(self.rows)  # E: unsupported

    def max_call(self) -> Annotated[None, Action()]:
        self.ys = max(self.rows)  # E: unsupported

    def min_of_two(self) -> Annotated[None, Action()]:
        self.ys = min(self.xs, self.ys)  # E: unsupported

    def dict_call(self) -> Annotated[None, Action()]:
        self.table = dict(self.table)

    def dict_call_of_pairs(self) -> Annotated[None, Action()]:
        self.table = dict([(1, self.xs)])  # E: unsupported

    def dict_call_of_items(self) -> Annotated[None, Action()]:
        self.table = dict(self.table.items())

    def dict_call_of_zip(self) -> Annotated[None, Action()]:
        self.table = dict(zip([1, 2], [self.xs, self.ys]))  # E: unsupported

    def copy_method(self) -> Annotated[None, Action()]:
        self.grid = self.rows.copy()  # E: unsupported

    def copy_method_of_a_dict(self) -> Annotated[None, Action()]:
        self.table = self.table.copy()

    def values_method(self) -> Annotated[None, Action()]:
        self.grid = list(self.table.values())  # E: unsupported

    def items_method(self) -> Annotated[None, Action()]:
        self.grid = [v for k, v in self.table.items()]  # E: unsupported

    def get_method(self) -> Annotated[None, Action()]:
        self.ys = self.table.get(0, self.xs)  # E: unsupported

    def get_method_of_an_element(self) -> Annotated[None, Action()]:
        self.ys = self.table.get(0, [])  # E: unsupported

    def pop_method(self) -> Annotated[None, Action()]:
        self.ys = self.rows.pop()  # E: unsupported

    def setdefault_method_result(self) -> Annotated[None, Action()]:
        self.ys = self.table.setdefault(1, [])  # E: unsupported

    def conditional(self) -> Annotated[None, Action()]:
        self.ys = self.xs if self.size == 0 else self.ys  # E: unsupported

    def conditional_in_a_display(self) -> Annotated[None, Action()]:
        self.rows = [self.xs if self.size == 0 else self.ys]  # E: unsupported

    def or_operator(self) -> Annotated[None, Action()]:
        self.ys = self.xs or self.ys  # E: unsupported

    def and_operator(self) -> Annotated[None, Action()]:
        self.ys = self.xs and self.ys  # E: unsupported

    def indexed_display(self) -> Annotated[None, Action()]:
        self.ys = [self.xs, self.ys][0]  # E: unsupported

    def indexed_spread(self) -> Annotated[None, Action()]:
        self.ys = [*[self.xs]][0]  # E: unsupported

    def slice_of_a_display(self) -> Annotated[None, Action()]:
        self.rows = [self.xs, self.ys][:1]  # E: unsupported

    def list_of_a_display(self) -> Annotated[None, Action()]:
        self.rows = list([self.xs])  # E: unsupported

    def sorted_display(self) -> Annotated[None, Action()]:
        self.rows = sorted([self.xs, self.ys])  # E: unsupported

    def unpack_a_field(self) -> Annotated[None, Action()]:
        a, b = self.rows
        self.ys = a  # E: unsupported

    def unpack_starred(self) -> Annotated[None, Action()]:
        a, *b = self.rows
        self.grid = b  # E: unsupported

    def unpack_in_a_loop(self) -> Annotated[None, Action()]:
        for r in self.rows:
            self.ys = r  # E: unsupported

    def unpack_in_a_loop_over_items(self) -> Annotated[None, Action()]:
        for k, v in self.table.items():
            self.ys = v  # E: unsupported

    def unpack_in_a_loop_over_enumerate(self) -> Annotated[None, Action()]:
        for i, r in enumerate(self.rows):
            self.ys = r  # E: unsupported

    def unpack_in_a_loop_over_keys(self) -> Annotated[None, Action()]:
        for k in self.table:
            self.xs = [k]

    def store_a_loop_variable(self) -> Annotated[None, Action()]:
        for r in self.rows:
            self.table[r[0]] = r  # E: unsupported unsupported

    def bind_two_names(self) -> Annotated[None, Action()]:
        a = b = self.xs
        self.rows = [a]  # E: unsupported

    def bind_a_fresh_list_twice(self) -> Annotated[None, Action()]:
        a = b = [1]
        a.append(2)  # E: unsupported

    def bind_a_tuple_twice(self) -> Annotated[None, Action()]:
        a, b = self.xs, self.xs
        self.rows = [a]  # E: unsupported

    def bind_another_name(self) -> Annotated[None, Action()]:
        a = [1]
        b = a
        a.append(2)  # E: unsupported

    def bind_another_name_then_store(self) -> Annotated[None, Action()]:
        a = [1]
        b = a
        self.rows = [b]
        a.append(2)  # E: unsupported

    def add_to_an_alias(self) -> Annotated[None, Action()]:
        mine = self.xs
        mine += [1]  # E: unsupported

    def add_to_a_local(self) -> Annotated[None, Action()]:
        mine = [1]
        mine += [2]
        self.xs = mine

    def repeat_a_local_in_place(self) -> Annotated[None, Action()]:
        mine = [[1]]
        mine *= 2
        mine[0].append(2)  # E: unsupported

    def add_a_field_to_a_local(self) -> Annotated[None, Action()]:
        mine = []
        mine += self.rows
        mine[0].append(2)  # E: unsupported

    def local_repeats_a_display(self) -> Annotated[None, Action()]:
        mine = [[0]] * 2
        mine[0].append(1)  # E: unsupported

    def local_from_a_comprehension(self) -> Annotated[None, Action()]:
        mine = [r for r in self.rows]
        mine[0].append(1)  # E: unsupported

    def local_from_a_slice(self) -> Annotated[None, Action()]:
        mine = self.rows[:]
        mine[0].append(1)  # E: unsupported

    def local_from_a_copy(self) -> Annotated[None, Action()]:
        mine = [list(r) for r in self.rows]
        mine[0].append(1)

    def local_from_a_dict_merge(self) -> Annotated[None, Action()]:
        mine = self.table | {}
        mine[0].append(1)  # E: unsupported

    def local_from_a_call(self) -> Annotated[None, Action()]:
        mine = list(reversed(self.rows))
        mine[0].append(1)  # E: unsupported

    def local_from_zip(self) -> Annotated[None, Action()]:
        mine = list(zip(self.rows, self.grid))
        mine[0][0].append(1)  # E: unsupported

    def pass_a_field_to_an_action(self) -> Annotated[None, Action()]:
        self.keeps(self.xs)  # E: unsupported

    def pass_a_local_to_an_action(self) -> Annotated[None, Action()]:
        mine = [1]
        self.keeps(mine)
        mine.append(2)  # E: unsupported

    def pass_a_copy_to_an_action(self) -> Annotated[None, Action()]:
        self.keeps(list(self.xs))
        self.keeps([1])

    def pass_a_field_to_a_method_that_returns_it(self) -> Annotated[None, Action()]:
        self.ys = self.same(self.xs)  # E: unsupported

    def pass_a_local_to_a_method_that_returns_it(self) -> Annotated[None, Action()]:
        mine = [1]
        self.ys = self.same(mine)  # E: unsupported
        mine.append(2)  # E: unsupported

    def keeps(self, v: list[int]) -> Annotated[None, Action()]:
        self.ys = v

    def same(self, v: list[int]) -> list[int]:
        return v
