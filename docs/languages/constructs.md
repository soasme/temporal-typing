# Constructs

<!-- Written by scripts/constructs.py from the tests: do not edit. -->

What each front-end reads and what it refuses, with the diagnostic it
gives, as its tests check it. [checker.md §9](../checker.md) says what
each code means. The Rust and Blood front-ends, experimental, have no
case in this page yet; blood/cases holds Blood's.

## Python

### The conformance suite

The verdict a checker owes each model of `tests/checker`: a PASS or FAIL
model is read and checked; an ERROR one is refused.

| Case | Model | Expected |
| --- | --- | --- |
| `bodies.py` | `asserted` | FAIL assertion take |
| `bodies.py` | `guarded` | PASS |
| `bodies.py` | `indexed` | FAIL runtime pop |
| `bodies.py` | `mutated` | PASS (warns unannotated-mutator) |
| `by_contract.py` | `as_written` | PASS |
| `by_contract.py` | `by_contract` | PASS |
| `by_contract.py` | `contract_first` | FAIL contract wrong |
| `by_contract.py` | `precondition` | FAIL precondition bump |
| `by_contract.py` | `domain_lacks` | FAIL contract bump |
| `by_contract.py` | `not_a_contract` | ERROR bad-model |
| `by_contract.py` | `no_result_domain` | ERROR missing-domain |
| `contracts.py` | `halve_model` | PASS |
| `contracts.py` | `misbound_model` | ERROR bad-binding |
| `contracts.py` | `no_domain_model` | ERROR missing-domain |
| `contracts.py` | `empty_domain_model` | ERROR vacuous |
| `cover.py` | `reached` | PASS |
| `cover.py` | `guarded_away` | FAIL cover can_fill |
| `cover.py` | `constrained_away` | FAIL cover can_fill |
| `cover.py` | `initial` | PASS |
| `cover.py` | `failure_first` | FAIL invariant small |
| `cover.py` | `primed` | ERROR level-error |
| `drift.py` | `value_drift` | FAIL conformance inc |
| `drift.py` | `frame_drift` | FAIL conformance move |
| `drift.py` | `agreeing` | PASS |
| `imported_contracts.py` | `unread_trusted` | PASS (warns unread-body) |
| `imported_contracts.py` | `unread_precondition` | FAIL precondition parse_count (warns unread-body) |
| `imported_contracts.py` | `read_checked` | PASS |
| `imported_contracts.py` | `stub_trusted` | PASS |
| `imported_contracts.py` | `stub_precondition` | FAIL precondition loads |
| `imported_contracts.py` | `stub_too_loose` | FAIL invariant small |
| `imported_contracts_refused.py` | `same_module` | ERROR unsupported |
| `imported_contracts_refused.py` | `in_a_predicate` | ERROR unsupported |
| `imported_contracts_refused.py` | `no_result_domain` | ERROR missing-domain (warns unread-body) |
| `opaque.py` | `trusted` | PASS |
| `opaque.py` | `precondition` | FAIL precondition parse |
| `opaque.py` | `too_loose` | FAIL invariant bounded |
| `opaque.py` | `domain_lacks` | FAIL contract parse |
| `opaque.py` | `no_result_domain` | ERROR missing-domain |
| `opaque.py` | `of_opaque` | ERROR bad-model |
| `python_meaning.py` | `meaning` | PASS |
| `replaced.py` | `replaced` | ERROR unsupported |
| `selections.py` | `counter` | PASS |
| `selections.py` | `typo_invariant` | ERROR unknown-name |
| `selections.py` | `typo_constant` | ERROR unknown-name |
| `selections.py` | `named_domain` | ERROR bad-model |
| `symmetry.py` | `with_property` | PASS (warns symmetry-dropped) |
| `symmetry.py` | `safety_only` | PASS |
| `units.py` | `broken_model` | ERROR unsupported |
| `units.py` | `conflicted_model` | ERROR role-conflict |
| `units.py` | `fine_model` | PASS |

### What the front-end refuses

Each line `tests/conformance` marks, as written there, and the diagnostic
the front-end gives it. The lines a fixture leaves unmarked are read.

#### across/lib.py

Functions main.py's actions call: a contract whose body is not read where they call it, and contracts of functions of other modules.

| Construct | Result |
| --- | --- |
| `return len(re.findall("x", text))` | `unsupported` |
| `def of_a_read_function(text: str) -> Annotated[int, Opaque(parse), Ensures(lambda result: result >= 0)]:` | `bad-clause` |
| `def of_two(text: str) -> Annotated[int, Opaque(json.loads, json.dumps)]:` | `bad-clause` |

#### across/main.py

Calls into other modules: parse's body is not read, so its contract is trusted; json.loads is taken by lib.loads.

| Construct | Result |
| --- | --- |
| `self.n = lib.parse("x")` | `unread-body` (warning) |
| `self.n = json.loads(text="1")` | `unsupported`, `bad-arity` |
| `self.n = json.loads("1", "2")` | `bad-arity` |
| `self.n = len(json.dumps(1))` | `unsupported` |
| `@spec(parses=Invariant(lambda s: json.loads(s.text) >= 0))` | `unsupported` |

#### bodies.py

Action bodies: what they may write, call and do.

| Construct | Result |
| --- | --- |
| `xs.append(1)` | `unsupported` |
| `raise ValueError("too many")` | `unsupported` |
| `raise ValueError("second")` | `unsupported` |
| `self.cap = 3` | `bad-write` |
| `self.missing = 1` | `unknown-name` |
| `self.count = math.floor(1)` | `unsupported` |
| `mine.append(1)` | `unsupported` |
| `xs.append(2)` | `unsupported` |
| `try:` | `unsupported` |
| `with open("x"):` | `unsupported` |
| `global G` | `unsupported` |
| `lambda: 0` | `unsupported` |
| `self.count = 1 / 2` | `unsupported` |
| `print("hi")` | `unsupported` |
| `while self.count < 3:` | `unsupported` |
| `def framed(self) -> Annotated[None, Action(), Modifies("count", "cap", "nope", "count")]:` | `bad-write`, `unknown-name`, `duplicate-clause` |
| `self.count = 0` | `bad-write` |
| `def dirtier(self) -> Pure[int]:` | `bad-write` |
| `def ping(self) -> Annotated[None, Action()]:` | `unsupported` |
| `def tidy(self) -> None:` | `unannotated-mutator` (warning) |
| `def forget(self, v: int) -> None:` | `unannotated-mutator` (warning) |

#### by_contract.py

A model's by_contract: contracts only, each once, with domains for their parameters and results.

| Construct | Result |
| --- | --- |
| `not_a_contract = Model(Doubler, by_contract=[plain])` | `bad-model` |
| `not_a_function = Model(Doubler, by_contract=[LIMIT])` | `bad-model` |
| `twice = Model(Doubler, domains={int: range(4)}, by_contract=[double, double])` | `duplicate-clause` |
| `no_result_domain = Model(Doubler, domains={int: range(4)}, by_contract=(name_of,))` | `missing-domain` |
| `not_a_list = Model(Doubler, by_contract=double)` | `bad-model` |
| `of_a_contract = Model(double, domains={int: range(4)}, by_contract=[double])` | `bad-model` |

#### clauses.py

Class clauses: levels, names, bindings and placement.

| Construct | Result |
| --- | --- |
| `sane_state=Assume(lambda s: s.x > 0)` | `level-error` |
| `stepping=Invariant(lambda s: prime(s.x) >= s.x)` | `level-error` |
| `temporal_step=ActionInvariant(lambda s: eventually(s.x > 0))` | `level-error` |
| `unfair=Property(lambda s: weak_fairness(s.inc()))` | `misplaced-clause` |
| `typo=Invariant(lambda s: s.y > 0)` | `unknown-name` |
| `two=Invariant(lambda s, t: s.x > 0)` | `bad-binding` |
| `none=Invariant(lambda: True)` | `bad-binding` |
| `enabled_value=Invariant(lambda s: enabled(s.x))` | `unsupported` |
| `not_a_lambda=Invariant(3)` | `bad-clause` |
| `calls_action=Invariant(lambda s: s.inc())` | `misplaced-clause` |
| `double_prime=ActionInvariant(lambda s: prime(prime(s.x)) == 0)` | `level-error` |
| `moving=Cover(lambda s: prime(s.x) > s.x)` | `level-error` |
| `ever=Cover(lambda s: eventually(s.x == 0))` | `level-error` |
| `two_covers=Cover(lambda s, t: s.x > 0)` | `bad-binding` |
| `def bare(self) -> Action():` | `misplaced-clause`, `unannotated-mutator` (warning) |

#### compile_error.py

Parses, but does not compile: the front-end reports what the compiler would.

| Construct | Result |
| --- | --- |
| `from __future__ import division` | `syntax-error` |

#### contracts.py

Function contracts: Requires and Ensures on a module-level function.

| Construct | Result |
| --- | --- |
| `def unbound(n: int) -> Annotated[int, Requires(lambda m: m > 0)]:` | `bad-binding` |
| `def no_result(n: int) -> Annotated[int, Requires(lambda n, result: result > 0)]:` | `bad-binding` |
| `def stepping(n: int) -> Annotated[int, Ensures(lambda n, result: prime(n) == result)]:` | `level-error` |
| `def acting(n: int) -> Annotated[int, Action(), Ensures(lambda n, result: True)]:` | `misplaced-clause` |
| `def only_invariant(n: int) -> Annotated[int, Invariant(lambda n: True)]:` | `misplaced-clause` |
| `def untyped(n) -> Annotated[int, Ensures(lambda n, result: True)]:` | `missing-type` |
| `xs.append(0)` | `unsupported` |
| `def keyword_only(n: int, *, k: int = 1) -> int:` | `unsupported` |
| `halve_missing = Model(halve)` | `missing-domain` |
| `halve_extras = Model(halve, domains={Nat: range(10)}, actions=["x"])` | `bad-model` |
| `plain_model = Model(prime)` | `bad-model` |

#### declarations.py

Specification classes: roles, initial values, methods and inheritance.

| Construct | Result |
| --- | --- |
| `@spec(positive=Invariant(lambda s: s.n >= 0), init=Invariant(lambda s: True))` | `duplicate-clause` |
| `a: State[Constant[int]] = 0` | `role-conflict` |
| `b: ClassVar[State[int]] = 0` | `role-conflict` |
| `c: State[Pure[int]] = 0` | `role-conflict` |
| `d: State[int]` | `no-init` |
| `e: State[list] = field(default_factory=list)` | `unsupported` |
| `f: State[object] = None` | `unsupported` |
| `def nothing(self) -> Annotated[None, Action()]: ...` | `no-transition` |
| `def untyped(self, x) -> Annotated[None, Action()]:` | `missing-type` |
| `def two_actions(self) -> Annotated[None, Action(), Action()]:` | `duplicate-clause` |
| `def pure_action(self) -> Annotated[Pure[int], Action()]:` | `role-conflict` |
| `def stray(self) -> Annotated[None, Requires(lambda s: True)]:` | `misplaced-clause` |
| `def pure_with_clause(self) -> Annotated[Pure[int], Ensures(lambda s, result: True)]:` | `misplaced-clause` |
| `def clause_on_method(self) -> Annotated[None, Action(), Invariant(lambda s: True)]:` | `misplaced-clause` |
| `def wrong_arity(self) -> Annotated[None, Action(lambda s: s.pick(1, 2) > 0)]:` | `bad-arity` |
| `def keyword_arity(self) -> Annotated[None, Action(lambda s: s.scaled(1, 2) > 0)]:` | `bad-arity` |
| `def keywords_only(*, k: int) -> Pure[int]:` | `unsupported` |
| `@staticmethod` | `unsupported` |
| `def helper() -> Pure[int]:` | `unsupported` |
| `init: Annotated[object, Init(lambda s: s.x == 0)] = None` | `misplaced-clause` |
| `self.limit = 0` | `bad-write` |
| `@spec` | `bad-clause` |
| `@spec(init=Init(lambda s: True))` | `duplicate-clause` |
| `@spec(3, x=Model)` | `bad-clause` |
| `child = Model(Child)` | `missing-domain` |
| `class OnForeign(Foreign):` | `unresolved-import` |
| `m: Count` | `no-init` |
| `@dataclass(slots=True)` | `misplaced-clause` |
| `@State` | `misplaced-clause` |
| `@Init` | `misplaced-clause` |
| `@spec()` | `misplaced-clause` |

#### duplicate/b/spec.py

The other file of the module name ``spec``, refused: Python has one.

| Construct | Result |
| --- | --- |
| ```"""The other file of the module name ``spec``, refused: Python has one."""``` | `duplicate-module` |

#### expressions.py

Predicates: each construct outside the subset, each name that is not a value, each call that is not one.

| Construct | Result |
| --- | --- |
| `def two_statements(s: "Exprs") -> bool:` | `unsupported` |
| `Pair = Annotated[int, Where(lambda x, y: True)]` | `bad-binding` |
| `invert=Invariant(lambda s: ~s.n == 0)` | `unsupported` |
| `shift=Invariant(lambda s: s.n << 1 == 0)` | `unsupported` |
| `is_int=Invariant(lambda s: s.n is 3)` | `unsupported` |
| `a_float=Invariant(lambda s: s.n == 1.5)` | `unsupported` |
| `an_ellipsis=Invariant(lambda s: s.n == ...)` | `unsupported` |
| `a_lambda=Invariant(lambda s: (lambda: 1) == 1)` | `unsupported` |
| `walrus=Invariant(lambda s: (m := s.n) > 0)` | `unsupported` |
| `an_fstring=Invariant(lambda s: f"{s.n}" == "1")` | `unsupported` |
| `a_yield=Invariant(lambda s: (yield s.n))` | `unsupported` |
| `a_class=Invariant(lambda s: Plain == 1)` | `unsupported` |
| `a_function=Invariant(lambda s: double == 1)` | `unsupported` |
| `unresolved=Invariant(lambda s: elsewhere == 1)` | `unresolved-import` |
| `unresolved_attribute=Invariant(lambda s: elsewhere.x == 1)` | `unresolved-import` |
| `not_an_expression=Invariant(lambda s: spec() == 1)` | `unsupported` |
| `a_module=Invariant(lambda s: math == 1)` | `unsupported` |
| `a_builtin=Invariant(lambda s: len == 1)` | `unsupported` |
| `operator_uncalled=Invariant(lambda s: s.total == 0)` | `unsupported` |
| `action_as_value=Invariant(lambda s: s.inc == 0)` | `unsupported` |
| `method_as_value=Invariant(lambda s: s.helper == 0)` | `unsupported` |
| `enum_missing=Invariant(lambda s: Color.BLUE == Color.RED)` | `unknown-name` |
| `module_attribute=Invariant(lambda s: math.pi == 3)` | `unsupported` |
| `value_attribute=Invariant(lambda s: s.xs.real == 0)` | `unsupported` |
| `bad_target=Invariant(lambda s: all(True for s.n in s.xs))` | `unsupported` |
| `star_call=Invariant(lambda s: max(*s.xs) > 0)` | `unsupported` |
| `keyword_operator=Invariant(lambda s: s.scaled(k=2) > 0)` | `unsupported`, `bad-arity` |
| `unknown_call=Invariant(lambda s: s.nothing() > 0)` | `unknown-name` |
| `method_call=Invariant(lambda s: s.helper() == 0)` | `unsupported` |
| `field_call=Invariant(lambda s: s.n() == 0)` | `unsupported` |
| `keyword_builtin=Invariant(lambda s: len(s.xs, x=1) == 0)` | `unsupported` |
| `bad_model_value=Invariant(lambda s: Proc(1) != Proc("q"))` | `unsupported` |
| `a_constructor=Invariant(lambda s: Plain() == 1)` | `unsupported` |
| `keyword_function=Invariant(lambda s: double(n=1) == 2)` | `unsupported`, `bad-arity` |
| `mutates=Invariant(lambda s: s.xs.append(1) is None)` | `unsupported` |
| `unknown_method=Invariant(lambda s: s.xs.upper() == 0)` | `unsupported` |
| `unresolved_call=Invariant(lambda s: elsewhere() == 0)` | `unresolved-import` |
| `unknown_function=Invariant(lambda s: missing() == 0)` | `unknown-name` |
| `a_print=Invariant(lambda s: print(s.n) is None)` | `unsupported` |
| `fair_keyword=Fairness(lambda s: weak_fairness(s.inc(), by=1))` | `unsupported` |
| `fair_nothing=Fairness(lambda s: weak_fairness())` | `bad-arity` |
| `fair_on_step=Fairness(lambda s: weak_fairness(s.inc(), on=prime(s.n)))` | `level-error` |
| `fair_unknown=Fairness(lambda s: weak_fairness(s.nothing()))` | `unknown-name` |
| `fair_field=Fairness(lambda s: weak_fairness(s.total()))` | `unsupported` |
| `temporal_keyword=Invariant(lambda s: always(s.n > 0, x=1))` | `unsupported`, `level-error` |
| `unchanged_step=Invariant(lambda s: unchanged(prime(s.n)))` | `level-error` |
| `enabled_nothing=Invariant(lambda s: enabled())` | `bad-arity` |
| `choose_not_lambda=Invariant(lambda s: choose(s.xs, 1) >= 0)` | `unsupported` |
| `choose_nothing=Invariant(lambda s: choose() >= 0)` | `bad-arity` |

#### imported.py

What runs when the module is imported and may change what it declares: the front-end reads the source as written, so it refuses each.

| Construct | Result |
| --- | --- |
| `def __setattr__(self, k: str, v: int) -> None:` | `unsupported` |
| `def __init_subclass__(cls) -> None:` | `unsupported` |
| `class Kind(metaclass=Meta):` | `unsupported` |
| `@patch` | `unsupported` |
| `@replace` | `unsupported` |
| `if True:` | `unsupported` |
| `@dataclass(frozen=True)` | `unsupported` |
| `Counter.inc = skip` | `unsupported` |
| `patch(Counter)` | `unsupported` |
| `if __debug__:` | `unsupported` |

#### imports/broken.py

| Construct | Result |
| --- | --- |
| `x = = 1` | `syntax-error` |

#### imports/pkg/main.py

| Construct | Result |
| --- | --- |
| `from temporal_typing import Model, Nope` | `unknown-name` |
| `from typing import Annotated, Unheard` | `unknown-name` |
| `from typing_extensions import TypeIs, Unheard_of` | `unknown-name` |
| `from .lib import LIMIT, Counter, nothing` | `unknown-name` |
| `from .... import far` | `unresolved-import` |
| `external = Model(Thing)` | `unresolved-import` |
| `bad_constraint = Model(Counter, state_constraint=lambda s: s.m < 3)` | `unknown-name` |

#### limits.py

Inputs built to be slow: each must load in time, with a diagnostic where one is due.

| Construct | Result |
| --- | --- |
| `v19 = (v18, v18)` | `unsupported` |
| `Loop = Annotated[Again, Where(lambda x: x > 0)]` | `unknown-name` |
| `Again = Loop` | `unsupported` |
| `huge = Model(C, domains={int: [v29]})` | `missing-domain` |

#### models.py

Models: constants, domains, selections and symmetry.

| Construct | Result |
| --- | --- |
| `unbound = Model(Lock, domains={Proc: PROCS, Small: range(3)})` | `unbound-constant` |
| `missing = Model(Lock, constants={"procs": PROCS}, domains={Small: range(3)})` | `missing-domain` |
| `unused = Model(Lock, constants={"procs": PROCS}, domains={Proc: PROCS, Small: range(3), str: ["x"]})` | `unused-domain` (warning) |
| `empty = Model(Lock, constants={"procs": PROCS}, domains={Proc: PROCS, Small: []})` | `vacuous` |
| `wrong = Model(Lock, constants={"procs": PROCS, "limit": "two"}, domains={Proc: [1], Small: range(3)})` | `bad-domain` |
| `by_name = Model(Lock, constants={"procs": PROCS}, domains={"take.p": PROCS, Small: range(3)})` | `bad-model`, `missing-domain` |
| `no_actions = Model(Lock, constants={"procs": PROCS}, actions=[])` | `no-actions` |
| `constants={"procs": PROCS, "owner": None}` | `unknown-name` |
| `domains={Proc: PROCS, Small: range(3)}` | `unused-domain` (warning) |
| `actions=["take", "tak"]` | `unknown-name` |
| `invariants=["owned", "settles"]` | `unknown-name` |
| `properties=["settles", "settles"]` | `duplicate-clause` |
| `colour=1` | `bad-model` |
| `symmetric = Model(Lock, constants={"procs": Symmetry(PROCS)}, domains={Proc: PROCS, Small: range(3)})` | `symmetry-dropped` (warning) |
| `not_a_spec = Model(PROCS)` | `bad-model` |
| `deadlock = Model(Lock, constants={"procs": PROCS}, domains={Proc: PROCS, Small: range(3)}, check_deadlock=1)` | `bad-model` |

#### names.py

Names: every name read is bound somewhere, and a top-level read comes after its binding.

| Construct | Result |
| --- | --- |
| `early = LATER + 1` | `unknown-name` |
| `undefined_here = nowhere` | `unknown-name` |
| `items = [size for _ in range(2)]` | `unknown-name` |
| `unknown_in_class = [missing_name for _ in range(2)]` | `unknown-name` |
| `return self.size * width` | `unknown-name` |
| `@decorate` | `unknown-name`, `unsupported` |

#### opaque.py

Opaque functions: the body is not read, and only an action's body calls one.

| Construct | Result |
| --- | --- |
| `def twice() -> Annotated[int, Opaque(), Opaque()]:` | `duplicate-clause` |
| `def with_argument() -> Annotated[int, Opaque(1)]:` | `bad-clause` |
| `def typed(n: Annotated[int, Opaque()]) -> Annotated[int, Ensures(lambda result: True)]:` | `misplaced-clause` |
| `return roll()` | `unsupported` |
| `def checked(n: int) -> Annotated[int, Ensures(lambda n, result: result != roll())]:` | `unsupported` |
| `rerolled=Invariant(lambda s: s.n != roll())` | `unsupported` |
| `def opaque_action(self) -> Annotated[None, Action(), Opaque()]:` | `misplaced-clause` |
| `return roll()` | `unsupported` |
| `def via_helper(self) -> Pure[int]:` | `unsupported` |
| `def marked(self) -> Annotated[int, Opaque()]:` | `misplaced-clause` |
| `constrained = Model(Dice, domains={int: range(10)}, state_constraint=lambda s: s.n < roll())` | `unsupported` |
| `of_opaque = Model(roll)` | `bad-model` |
| `named = Model(Dice, domains={int: range(10)}, by_contract=[roll])` | `bad-model` |

#### refinement/concrete.py

| Construct | Result |
| --- | --- |
| `def forgets_total(self) -> Refines[Tally]:` | `missing-mapping` |
| `return Refines(total=self.yes, votes=self.no)` | `unknown-name` |
| `return Refines(total=self.maybe)` | `unknown-name` |
| `def not_a_mapping(self) -> Refines[Tally]:` | `unsupported` |
| `def refines_nothing(self) -> Refines[Model]:` | `unknown-name` |
| `def refines_tally(self) -> Refines[Tally]:` | `missing-mapping` |

#### scopes.py

Scopes as Python has them: a comprehension's variables are its own, a walrus in one binds the module's name, an annotation in a class reads the class's names, and a comprehension in a class reads a function's around it.

| Construct | Result |
| --- | --- |
| `leaked = i` | `unknown-name` |
| `late = lambda: j` | `unknown-name` |
| `return k` | `unknown-name` |
| `lost = [gone for _ in range(2)]` | `unknown-name` |
| `halved = n // 2` | `unknown-name` |
| `shifted = m + 1` | `unknown-name` |
| `caught = err` | `unknown-name` |

#### sharing.py

A value held twice: Python holds one list, set or dict under two names, where a checker holds two copies.

| Construct | Result |
| --- | --- |
| `self.ys = self.xs` | `unsupported` |
| `self.ys = mine` | `unsupported` |
| `self.ys = self.xs if flag else self.zs` | `unsupported` |
| `self.rows = [self.xs]` | `unsupported` |
| `self.table[1] = self.xs` | `unsupported` |
| `self.rows.append(self.xs)` | `unsupported` |
| `self.ys = self.rows[0]` | `unsupported` |
| `self.ys = self.view()` | `unsupported` |
| `self.ys = v` | `unsupported` |
| `fresh.append(2)` | `unsupported` |
| `acc.append(i)` | `unsupported` |
| `for x in self.xs:` | `unsupported` |
| `self.grid = self.rows[:]` | `unsupported` |
| `mine[0].append(1)` | `unsupported` |
| `self.ys.append(7)` | `unsupported` |
| `self.rows.extend([self.xs])` | `unsupported` |
| `self.table.update({1: self.xs})` | `unsupported` |
| `self.rows = self.rows + [self.xs]` | `unsupported` |
| `self.rows = [self.xs] * 2` | `unsupported` |
| `self.rows = [*self.rows, self.xs]` | `unsupported` |
| `self.ys = [r for r in self.rows][0]` | `unsupported` |
| `mine[0].append(1)` | `unsupported` |
| `gathered[0].append(1)` | `unsupported` |
| `kept[0].append(1)` | `unsupported` |
| `mine[0] += [2]` | `unsupported` |
| `self.table[0].append(1)` | `unsupported` |

#### sharing_forms.py

Every form that puts a list, set or dict under a second name, or twice in one container, is refused where a body changes it in place.

| Construct | Result |
| --- | --- |
| `self.rows.extend([self.xs])` | `unsupported` |
| `self.grid.extend(self.rows)` | `unsupported` |
| `self.rows.extend(self.rows)` | `unsupported` |
| `self.grid.extend(reversed(self.rows))` | `unsupported` |
| `self.grid.extend(self.rows[1:])` | `unsupported` |
| `self.grid.extend([r for r in self.rows])` | `unsupported` |
| `self.table.update({1: self.xs})` | `unsupported` |
| `self.table.update(self.table)` | `unsupported` |
| `self.table.update([(1, self.xs)])` | `unsupported` |
| `self.table.update(x=self.xs)` | `unsupported` |
| `self.rows.append(self.xs)` | `unsupported` |
| `self.rows.append(self.rows[0])` | `unsupported` |
| `self.rows.insert(0, self.xs)` | `unsupported` |
| `self.table.setdefault(1, self.xs)` | `unsupported` |
| `self.rows[0] = self.xs` | `unsupported` |
| `self.table[1] = self.table[0]` | `unsupported` |
| `self.rows[:] = [self.xs]` | `unsupported` |
| `self.rows[1:] = self.rows` | `unsupported` |
| `self.xs[:1] = self.ys` | `unsupported` |
| `self.rows = self.rows + [self.xs]` | `unsupported` |
| `self.rows = self.rows + self.rows` | `unsupported` |
| `self.rows = [self.xs] * 2` | `unsupported` |
| `self.rows = [[0]] * 2` | `unsupported` |
| `self.rows = self.rows * 2` | `unsupported` |
| `self.rows = 2 * self.rows` | `unsupported` |
| `self.table = self.table \| {1: self.xs}` | `unsupported` |
| `self.table = self.table \| self.table` | `unsupported` |
| `self.table = {**self.table, 1: self.xs}` | `unsupported` |
| `self.table = {**self.table, **self.table}` | `unsupported` |
| `self.grid = [*self.rows]` | `unsupported` |
| `self.rows = [*self.rows, *self.rows]` | `unsupported` |
| `self.table \|= {1: self.xs}` | `unsupported` |
| `self.rows += [self.xs]` | `unsupported` |
| `self.rows += self.rows` | `unsupported` |
| `self.rows *= 2` | `unsupported` |
| `self.rows = [self.xs, self.xs]` | `unsupported` |
| `self.rows = list((self.xs, self.ys))` | `unsupported` |
| `self.rows = [mine, mine]` | `unsupported` |
| `self.table = {1: self.xs}` | `unsupported` |
| `self.table = {1: self.ys, 2: self.ys}` | `unsupported` |
| `self.grid = [r for r in self.rows]` | `unsupported` |
| `self.rows = [self.xs for _ in range(2)]` | `unsupported` |
| `self.rows = [mine for _ in range(2)]` | `unsupported` |
| `self.ys = [r for r in self.rows][0]` | `unsupported` |
| `self.rows = [v for v in [self.xs, self.ys]]` | `unsupported` |
| `self.table = {k: self.xs for k in range(2)}` | `unsupported` |
| `self.grid = list(r for r in self.rows)` | `unsupported` |
| `self.grid = self.rows[:]` | `unsupported` |
| `self.grid = self.rows[::-1]` | `unsupported` |
| `self.grid = list(self.rows)` | `unsupported` |
| `self.grid = list(tuple(self.rows))` | `unsupported` |
| `self.grid = sorted(self.rows)` | `unsupported` |
| `self.grid = list(reversed(self.rows))` | `unsupported` |
| `self.ys = list(enumerate(self.rows))[0][1]` | `unsupported` |
| `self.grid = [a for a, b in zip(self.rows, self.grid)]` | `unsupported` |
| `self.grid = [a for a, b in zip(self.rows, self.rows)]` | `unsupported` |
| `self.ys = min(self.rows)` | `unsupported` |
| `self.ys = max(self.rows)` | `unsupported` |
| `self.ys = min(self.xs, self.ys)` | `unsupported` |
| `self.table = dict([(1, self.xs)])` | `unsupported` |
| `self.table = dict(zip([1, 2], [self.xs, self.ys]))` | `unsupported` |
| `self.grid = self.rows.copy()` | `unsupported` |
| `self.grid = list(self.table.values())` | `unsupported` |
| `self.grid = [v for k, v in self.table.items()]` | `unsupported` |
| `self.ys = self.table.get(0, self.xs)` | `unsupported` |
| `self.ys = self.table.get(0, [])` | `unsupported` |
| `self.ys = self.rows.pop()` | `unsupported` |
| `self.ys = self.table.setdefault(1, [])` | `unsupported` |
| `self.ys = self.xs if self.size == 0 else self.ys` | `unsupported` |
| `self.rows = [self.xs if self.size == 0 else self.ys]` | `unsupported` |
| `self.ys = self.xs or self.ys` | `unsupported` |
| `self.ys = self.xs and self.ys` | `unsupported` |
| `self.ys = [self.xs, self.ys][0]` | `unsupported` |
| `self.ys = [*[self.xs]][0]` | `unsupported` |
| `self.rows = [self.xs, self.ys][:1]` | `unsupported` |
| `self.rows = list([self.xs])` | `unsupported` |
| `self.rows = sorted([self.xs, self.ys])` | `unsupported` |
| `self.ys = a` | `unsupported` |
| `self.grid = b` | `unsupported` |
| `self.ys = r` | `unsupported` |
| `self.ys = v` | `unsupported` |
| `self.ys = r` | `unsupported` |
| `self.table[r[0]] = r` | `unsupported` |
| `self.rows = [a]` | `unsupported` |
| `a.append(2)` | `unsupported` |
| `self.rows = [a]` | `unsupported` |
| `a.append(2)` | `unsupported` |
| `a.append(2)` | `unsupported` |
| `mine += [1]` | `unsupported` |
| `mine[0].append(2)` | `unsupported` |
| `mine[0].append(2)` | `unsupported` |
| `mine[0].append(1)` | `unsupported` |
| `mine[0].append(1)` | `unsupported` |
| `mine[0].append(1)` | `unsupported` |
| `mine[0].append(1)` | `unsupported` |
| `mine[0].append(1)` | `unsupported` |
| `mine[0][0].append(1)` | `unsupported` |
| `self.keeps(self.xs)` | `unsupported` |
| `mine.append(2)` | `unsupported` |
| `self.ys = self.same(self.xs)` | `unsupported` |
| `self.ys = self.same(mine)` | `unsupported` |
| `mine.append(2)` | `unsupported` |

#### statements.py

Bodies: each statement and write outside the subset, and what a body may change in place.

| Construct | Result |
| --- | --- |
| `@spec(the_state=Invariant(lambda s: s == s))` | `unsupported` |
| `def bare_requires(self) -> Annotated[None, Action(), Requires(lambda: True)]:` | `bad-binding` |
| `x: int` | `unsupported` |
| `counted([1])` | `unsupported` |
| `self.n + 1` | `unsupported` |
| `del self.n` | `unsupported` |
| `def inner() -> None:` | `unsupported` |
| `class Inner:` | `unsupported` |
| `self = Stmts()` | `unsupported` |
| `y += 1` | `unknown-name` |
| `ys = [row.append(1) for row in self.rows]` | `unsupported` |
| `self.helper().append(1)` | `unsupported` |
| `nowhere.append(1)` | `unknown-name` |
| `def selfless() -> Pure[int]:` | `unsupported` |
| `def util() -> None:` | `unsupported` |
| `async def later(self) -> Annotated[None, Action()]:` | `unsupported` |
| `self.n = prime(self.n)` | `misplaced-clause` |
| `def tick() -> Annotated[None, Action()]:` | `unsupported` |

#### types.py

Annotations: each type, clause argument and union a checker cannot read, and the enums and literals it can.

| Construct | Result |
| --- | --- |
| `Unread = float` | `unsupported` |
| `UnreadList = list[float]` | `unsupported` |
| `stray_keyword: State[Annotated[int, Where(lambda x: True, by=1)]] = 0` | `bad-clause` |
| `defaulted: State[Annotated[int, Where(lambda x=1: True)]] = 0` | `unsupported` |
| `starred: State[Annotated[int, Where(starry)]] = 0` | `unsupported` |
| `unresolved_where: State[Annotated[int, Where(elsewhere)]] = 0` | `unresolved-import` |
| `a_function: State[double] = 0` | `unsupported` |
| `a_call: State[double(1)] = 0` | `unsupported` |
| `unresolved: State[elsewhere] = 0` | `unresolved-import` |
| `a_module_value: State[math.pi] = 0` | `unsupported` |
| `alias_args: State[Alias[int]] = 0` | `unsupported` |
| `unread_annotated: State[Annotated[float, Where(lambda x: x > 0)]] = 0` | `unsupported` |
| `optional_two: State[Optional[int, str]] = 0` | `unsupported` |
| `literal_float: State[Literal[1.5]] = 0` | `unsupported` |
| `typing_protocol: State[typing.Protocol] = 0` | `unsupported` |
| `typing_any: State[typing.Any] = 0` | `unsupported` |
| `bare_where: State[Annotated[int, Where]] = 0` | `bad-clause` |
| `role_in_union: State[Union[Constant[int], str]] = 0` | `role-conflict` |
| `unread_member: State[Union[float, int]] = 0` | `unsupported` |
| `empty_union: State[Union[()]] = 0` | `unsupported` |
| `dict_one: State[dict[int]] = 0` | `unsupported` |
| `set_two: State[set[int, str]] = 0` | `unsupported` |
| `bad_string: State["(("] = 0` | `unsupported` |
| `no_literal: State[Literal[()]] = 0` | `unsupported` |
| `unread_annotated_list: State[Annotated[list[float], Where(lambda x: True)]] = ()` | `unsupported` |
| `unread_list_member: State[Union[list[float], int]] = 0` | `unsupported` |
| `pure_state: Pure[State[int]] = 0` | `role-conflict` |
| `def varargs(self, *ks: int) -> Annotated[None, Action()]:` | `unsupported` |
| `both: Both` | `unsupported` |
| `foreign: Foreign` | `unsupported` |
| `box: Box[int]` | `unsupported` |
| `role: State[int]` | `role-conflict` |
| `clause: Annotated[int, Requires(lambda s: True)]` | `misplaced-clause` |

#### unread.py

What is refused is still known: a field whose type has no meaning or does not read is still a variable a method writes and a constant a model binds, and an action without a transition is still the action an override overrides.

| Construct | Result |
| --- | --- |
| `x: State[Plain] = 0` | `unsupported` |
| `k: Constant[Plain]` | `unsupported` |
| `d: State[dict] = None` | `unsupported` |
| `def touch(self) -> None:` | `unannotated-mutator` (warning) |
| `def clear(self) -> None:` | `unannotated-mutator` (warning) |
| `unbound = Model(Opaque)` | `unbound-constant` |
| `def go(self) -> Annotated[None, Action()]: ...` | `no-transition` |
| `def go(self) -> Annotated[None, Action()]: ...` | `no-transition`, `duplicate-clause` |

## TypeScript

### The conformance suite

The verdict a checker owes each model of `tests/checker`'s TypeScript cases.

| Case | Model | Expected |
| --- | --- | --- |
| `by_contract.ts` | `asWritten` | PASS |
| `by_contract.ts` | `byContract` | PASS |
| `by_contract.ts` | `contractFirst` | FAIL contract wrong |
| `by_contract.ts` | `precondition` | FAIL precondition bump |
| `by_contract.ts` | `domainLacks` | FAIL contract bump |
| `by_contract.ts` | `notAContract` | ERROR bad-model |
| `by_contract.ts` | `noResultDomain` | ERROR missing-domain |
| `cover.ts` | `reached` | PASS |
| `cover.ts` | `guardedAway` | FAIL cover canFill |
| `cover.ts` | `constrainedAway` | FAIL cover canFill |
| `cover.ts` | `initial` | PASS |
| `cover.ts` | `failureFirst` | FAIL invariant small |
| `cover.ts` | `primed` | ERROR level-error |
| `opaque.ts` | `trusted` | PASS |
| `opaque.ts` | `precondition` | FAIL precondition parse |
| `opaque.ts` | `tooLoose` | FAIL invariant bounded |
| `opaque.ts` | `domainLacks` | FAIL contract parse |
| `opaque.ts` | `noResultDomain` | ERROR missing-domain |
| `opaque.ts` | `ofOpaque` | ERROR bad-model |
| `replaced.ts` | `replaced` | ERROR unsupported |

### What the front-end reads and refuses

Each case of `typescript/tests/frontend.test.ts`, and the diagnostics it
expects.

#### Numbers

| Construct | Result |
| --- | --- |
| number arithmetic keeps to the safe integers | read |
| bigint arithmetic is unbounded | read |
| % is the remainder of truncation | read |
| / of numbers is refused, and taken under Math.floor and Math.trunc | `unsupported` |
| / of bigints truncates | read |
| a fraction or an unsafe integer is refused | `unsupported` |
| ++, --, += and friends write their variable | read |
| Math.min and Math.max of several fold | read |
| a Math of the program's own is not JavaScript's | `unsupported` |

#### Conditions

| Construct | Result |
| --- | --- |
| a branch TypeScript knows is dead reads its variables as declared | read |
| a number as a condition is a comparison with 0 | read |
| an array as a condition is refused: it is always true | `unsupported` |
| an optional array as a condition is a test of undefined | read |
| && and \|\| of booleans only | `unsupported` |
| == and != are refused | `unsupported` |
| === of arrays is refused, and equal compares them | `unsupported` |
| === undefined of anything is identity | read |
| ?? and ! test undefined | read |
| null is refused | `unsupported` |

#### Arrays, sets and maps

| Construct | Result |
| --- | --- |
| indexing reads by position, and fails out of range | read |
| push, pop and shift change a variable | read |
| array methods with an index go over the enumeration | read |
| sort takes an ascending comparator | `unsupported` |
| a spread is a concatenation | read |
| a set's methods are the set operators | read |
| a set of arrays is refused: Set compares them by reference | `unsupported` |
| iterating a Set or Map is refused: it shows insertion order | `unsupported` |
| a Map from a set's spread is map.from_set | read |
| new Map(m).set(k, v) is map.put; m.get(k) is undefined where k is not a key | read |
| a change in place in an expression is refused | `unsupported` |

#### Aliasing

| Construct | Result |
| --- | --- |
| a variable assigned another's array is refused | `unsupported` |
| a local copy changes in place, and is then assigned | read |
| a local that shares the state is not changed in place | `unsupported` |
| the state is not changed in place while a local shares it | `unsupported` |
| a local given to the state is not changed after | `unsupported` |

#### Statements

| Construct | Result |
| --- | --- |
| a for ... of over an array is a for | read |
| a for (;;) is a while | read |
| continue in a for (;;) is refused: it would skip the update | `unsupported` |
| a throw before a change refuses the step; after one it is refused | `unsupported` |
| assert is an obligation | read |
| an expression thrown away is refused | `unsupported` |
| a destructuring of a tuple reads its fields | read |

#### Specifications

| Construct | Result |
| --- | --- |
| a default is an initial value; an init clause that mentions a variable replaces it | read |
| a variable with no initial value is reported | `no-init` |
| a prime in an invariant is above its level | `level-error` |
| an action field has no body; its predicate is the transition | read |
| a constructor's parameter property is a field | read |
| a method that changes the state without @action is reported | `unannotated-mutator` (warning) |
| a Pure getter and method are operators | read |
| an inherited spec keeps its base's clauses and variables | read |

#### Models

| Construct | Result |
| --- | --- |
| a missing domain is reported | `missing-domain` |
| a constant without a value is reported | `unbound-constant` |
| a domain no parameter has is a warning | `unused-domain` (warning) |
| model values are values of their sort | read |
| a literal union is its own domain | read |
| a type error is a syntax-error of no unit, and refuses the file's models | `syntax-error` |

#### Contracts

| Construct | Result |
| --- | --- |
| a contract's clauses bind its parameters by position | read |
| a function a body calls is read once | read |
| a contract a body calls is applied by its qualified name | read |
| byContract gives each contract the domains of its parameters and its result | read |
| byContract names contracts, each once | `duplicate-clause`, `bad-model`, `missing-domain` |
| an opaque contract's body is not read, and a model of one is refused | `bad-model`, `bad-clause` |
| an opaque function is called only from an action's body | `unsupported`, `bad-model` |
| a throw in a function is refused | `unsupported` |

#### What runs when a module is imported

| Construct | Result |
| --- | --- |
| a definition, an import and a name bound are read | read |
| a decorator of an action, which may replace it, is refused | `unsupported` |
| a decorator of a class is refused | `unsupported` |
| an assignment to the class or its prototype, as Counter.prototype.inc = f, is refused | `unsupported` |
| a call at the top of a module, as Object.defineProperty, is refused | `unsupported` |
| a statement at the top of a module other than a definition is refused | `unsupported` |
| a static block is refused | `unsupported` |

#### A value held twice

| Construct | Result |
| --- | --- |
| reads a copy held twice | read |
