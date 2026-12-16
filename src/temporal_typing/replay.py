"""Replay a counterexample a checker found on the code itself.

``tanny check --json`` gives each FAIL's steps as Temporal IR values
(docs/ir.md §2): the action of each step, its arguments, and the state
after it. ``replay`` imports the model's module, builds the specification's
object in the first state, calls each action's method with the step's
arguments, and compares the object with the checker's state after each step.
Then it confirms the failure in Python where Python can:

- ``invariant``: the invariant, or the ``Where`` of the variable it names,
  is false in the last state.
- ``runtime``, ``assertion``: the failing action raises in the last state
  with some argument of its domain whose guard holds: an ``AssertionError``
  for an assertion, another exception for a runtime failure. An exception
  raised by a ``raise`` statement is a refusal, the step not taken, and is
  no failure.
- ``deadlock``: no action, with any argument of its domain, can take a
  step in the last state: its guard is false or its body raises.
- ``property``: the steps are a lasso's prefix and loop; some action takes
  the last state back to the state the loop starts from, so the code can go
  round it forever. The property's falsity on the lasso is the checker's.

Every other kind (``action-invariant``, ``refinement``, ``conformance``...)
needs ``prime`` or a second specification, which only a checker evaluates:
its steps are replayed, and it is NOT CONFIRMED.

``from_itf`` makes a verdict of an ITF trace, as ``tanny check --itf``
writes it: each state's ``mbt::actionTaken`` and ``mbt::nondetPicks`` are
the step's action and arguments. It names no failure, so ``replay`` takes
its steps, compares the state after each, and confirms nothing: a
model-based test of the code.

The object is made with ``cls.__new__(cls)``, never ``__init__``: the
checker's first state is the whole of the state, and ``__init__`` may set it
otherwise, or do what a replay must not. Each constant is the model's value,
else the class's default. A ghost variable is the specification's, not the
code's: before each step it is set to the checker's value, and it is not
compared.
"""

from __future__ import annotations

import copy
import importlib.util
import inspect
import itertools
import linecache
import re
import sys
import types
import typing
from collections.abc import Generator, Iterable, Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass
from os import PathLike
from pathlib import Path
from typing import Any, Literal, Union

from . import Invariant, Model, ModelValue, Requires, Where, clauses_of
from .frontend import FunctionValue, ModelValueRef, Spec, load
from .frontend import Model as ModelIR

Status = Literal["REPRODUCED", "DIVERGED", "NOT CONFIRMED"]
TRACE = 0  # the version of the trace (docs/ir.md §10) replay reads
PathArg = Union[str, "PathLike[str]"]


@dataclass(frozen=True)
class Outcome:
    """What replaying one FAIL gave: its status, and what was seen."""

    file: str
    model: str
    status: Status
    detail: str

    def __str__(self) -> str:
        return f"{self.status} {self.file}::{self.model}  {self.detail}"


class _Stop(Exception):
    status: Status


class _Diverged(_Stop):
    status = "DIVERGED"


class _NotConfirmed(_Stop):
    status = "NOT CONFIRMED"


def replay(verdict: Mapping[str, Any], path: PathArg | None = None, roots: Iterable[PathArg] = ()) -> Outcome:
    """Replay ``verdict``, a FAIL as ``tanny check --json`` writes it, on the model in ``path``.

    ``path`` is the file the model is in, the verdict's ``file`` when
    omitted; ``roots`` are where its imports are looked up first.
    """
    file, name = str(verdict.get("file", "")), str(verdict.get("model", ""))
    try:
        if (version := verdict.get("temporal_trace", TRACE)) != TRACE:
            raise _NotConfirmed(f"its trace is of version {version}, and replay reads version {TRACE}")
        model, spec = _read(Path(path if path is not None else file), name, roots)
        with _imported(Path(model.location.path), model.qualname.rpartition(".")[0], [Path(r) for r in roots]) as module:
            runtime = getattr(module, name, None)
            if not isinstance(runtime, Model):
                raise _NotConfirmed(f"{name} is not a Model when its module runs")
            return Outcome(file, name, "REPRODUCED", _Replay(model, spec, runtime, module).run(verdict))
    except _Stop as e:
        return Outcome(file, name, e.status, str(e))


def from_itf(trace: Mapping[str, Any], model: str) -> dict[str, Any]:
    """The ITF trace ``trace`` (Apalache's ADR-015) of ``model``, as a verdict ``replay`` takes its steps of.

    Each state's ``mbt::actionTaken`` is its step's action, ``init`` the
    first's, and its ``mbt::nondetPicks`` that are ``Some`` the arguments.
    The verdict's file is the trace's ``source``; its trace is of the version
    replay reads (docs/ir.md §10). It names no failure.
    """
    variables = [v for v in trace["vars"] if not v.startswith("mbt::")]
    steps = [
        {
            "action": None if (action := state.get("mbt::actionTaken")) == "init" else action,
            "args": {p: _ir(x["value"]) for p, x in state.get("mbt::nondetPicks", {}).items() if x.get("tag") == "Some"},
            "state": {v: _ir(state[v]) for v in variables if v in state},
        }
        for state in trace["states"]
    ]
    source = trace.get("#meta", {}).get("source", "")
    return {"file": source, "model": model, "kind": None, "name": None, "temporal_trace": TRACE, "steps": steps}


def _ir(v: Any) -> Any:
    """An ITF value as the IR value (docs/ir.md §2) it is; a model value is its name, as ITF has it."""
    if isinstance(v, list):
        return {"seq": [_ir(x) for x in v]}
    if not isinstance(v, dict):
        return v
    if "#bigint" in v:
        return int(v["#bigint"])
    if "#tup" in v:
        return {"tuple": [_ir(x) for x in v["#tup"]]}
    if "#set" in v:
        return {"set": [_ir(x) for x in v["#set"]]}
    if "#map" in v:
        return {"map": [[_ir(a), _ir(b)] for a, b in v["#map"]]}
    if v.get("tag") == "None":
        return None
    return {"variant": [v.get("tag"), [] if v.get("value") == {} else [_ir(v.get("value"))]]}


def _read(path: Path, name: str, roots: Iterable[PathArg]) -> tuple[ModelIR, Spec]:
    """The model ``name`` of ``path`` and its specification, as the front-end reads them."""
    if path.suffix != ".py":
        raise _NotConfirmed(f"{path} is not a Python file")
    program = load([path], roots=roots)
    model = next((m for m in program.models if m.name == name and Path(m.location.path).resolve() == path.resolve()), None)
    if model is None:
        raise _NotConfirmed(f"no model {name} in {path}")
    if program.errors_of(model):
        raise _NotConfirmed(f"the front-end refuses it: {program.errors_of(model)[0]}")
    if not isinstance(model.spec, Spec):
        raise _NotConfirmed("a contract's failure is not replayed")
    return model, model.spec


@contextmanager
def _imported(path: Path, name: str, roots: list[Path]) -> Generator[types.ModuleType, None, None]:
    """``path`` run as the module ``name``, fresh, its package's root on ``sys.path`` while it is used."""
    root = path.resolve().parent
    for _ in range(name.count(".")):
        root = root.parent
    saved_path, saved = list(sys.path), sys.modules.get(name)
    sys.path[:0] = [str(r.resolve()) for r in [*roots, root]]
    try:
        spec = importlib.util.spec_from_file_location(name, path)
        if spec is None or spec.loader is None:
            raise _NotConfirmed(f"{path} cannot be imported")
        module = importlib.util.module_from_spec(spec)
        sys.modules[name] = module
        try:
            spec.loader.exec_module(module)
        except Exception as e:
            raise _NotConfirmed(f"{path} raises {type(e).__name__} when imported: {e}") from e
        yield module
    finally:
        sys.path[:] = saved_path
        if saved is None:
            sys.modules.pop(name, None)
        else:
            sys.modules[name] = saved


class _Replay:
    """One model, its specification as the front-end reads it and its class as Python runs it."""

    def __init__(self, model: ModelIR, spec: Spec, runtime: Model, module: types.ModuleType) -> None:
        self.model, self.spec, self.module = model, spec, module
        self.cls: type = runtime.spec
        self.hints = typing.get_type_hints(self.cls, include_extras=True)
        self.constants = dict(runtime.constants)
        self.named = _named([*model.constants.values(), *itertools.chain(*model.domains.values())])

    # -- the steps ----------------------------------------------------------

    def run(self, verdict: Mapping[str, Any]) -> str:
        steps = verdict.get("steps") or []
        if not steps:
            raise _NotConfirmed("no counterexample's steps")
        s = self.first(steps[0]["state"])
        for n, (before, step) in enumerate(itertools.pairwise(steps), 2):
            self.take(s, n, before["state"], step)
        kind, name, last = verdict.get("kind"), verdict.get("name") or "", len(steps)
        if kind == "invariant":
            return self.invariant(s, name, last)
        if kind in ("runtime", "assertion"):
            return self.failure(s, name, kind, last)
        if kind == "deadlock":
            return self.deadlock(s, last)
        if kind == "property":
            return self.lasso(s, verdict, steps)
        if kind is None:
            return f"its {last} steps are taken"
        raise _NotConfirmed(f"the {kind} failure is the checker's to confirm: its {last} steps are replayed")

    def first(self, state: Mapping[str, Any]) -> Any:
        s = object.__new__(self.cls)
        for c in self.spec.constants:
            if c in self.constants:
                value = self.constants[c]
            elif c in self.model.constants:
                value = self.python(self.model.constants[c])
            else:
                raise _NotConfirmed(f"the constant {c} has no value")
            object.__setattr__(s, c, value)
        for v, value in state.items():
            object.__setattr__(s, v, self.decode(value, self.hints.get(v)))
        return s

    def take(self, s: Any, n: int, before: Mapping[str, Any], step: Mapping[str, Any]) -> None:
        name = step["action"]
        action = self.spec.actions.get(name)
        if action is None or action.body is None:
            raise _NotConfirmed(f"{name} is not an action with a body: its step is not replayed")
        for v, f in self.spec.variables.items():
            if f.role == "ghost" and v in before:
                object.__setattr__(s, v, self.decode(before[v], self.hints.get(v)))
        args = {k: self.decode(v, self.params(name).get(k)) for k, v in step["args"].items()}
        call = _call(name, args)
        if self.guard(s, name, args) is False:
            raise _Diverged(f"at step {n}, {call}: its guard is false, where the checker takes the step")
        try:
            getattr(s, name)(**args)
        except Exception as e:
            raise _Diverged(f"at step {n}, {call}: raises {_exception(e)}, where the checker takes the step") from e
        diff = self.differs(s, step["state"])
        if diff:
            raise _Diverged(f"at step {n}, {call}: {diff}")

    def differs(self, s: Any, state: Mapping[str, Any]) -> str | None:
        """How ``s`` differs from the checker's ``state``, its ghosts aside; None when it does not."""
        for v, value in state.items():
            if self.spec.variables.get(v) is not None and self.spec.variables[v].role == "ghost":
                continue
            want, got = self.decode(value, self.hints.get(v)), getattr(s, v, None)
            if got != want:
                return f"{v} is {got!r} where the checker has {want!r}"
        return None

    # -- the failure ----------------------------------------------------------

    def invariant(self, s: Any, name: str, last: int) -> str:
        clause = next((c for k in self.cls.__mro__ if isinstance(c := clauses_of(k).get(name), Invariant)), None)
        if clause is None and name not in self.spec.variables:
            raise _NotConfirmed(f"no invariant {name}: its {last} steps are replayed")
        try:
            if clause is not None:
                holds = clause.predicate(s)
            else:  # the Where of the variable's type
                holds = all(w.predicate(getattr(s, name)) for w in _metadata(self.hints.get(name), Where))
        except NotImplementedError as e:
            raise _NotConfirmed(f"the invariant {name} uses a checker's primitive: its {last} steps are replayed") from e
        except Exception as e:
            raise _NotConfirmed(f"the invariant {name} raises {_exception(e)}: its {last} steps are replayed") from e
        if holds:
            raise _Diverged(f"the invariant {name} holds after step {last}, where the checker says it fails")
        return f"invariant {name} is false after step {last}"

    def failure(self, s: Any, name: str, kind: str, last: int) -> str:
        for args in self.calls(s, name):
            _, e = _attempt(s, name, args)
            if e is not None and isinstance(e, AssertionError) == (kind == "assertion"):
                return f"{_call(name, args)} raises {_exception(e)} after step {last}"
        raise _Diverged(f"no call of {name} fails after step {last}, where the checker says one does")

    def deadlock(self, s: Any, last: int) -> str:
        for name in self.model.actions:
            for args in self.calls(s, name):
                after, e = _attempt(s, name, args)
                if after is not None:
                    raise _Diverged(f"{_call(name, args)} takes a step after step {last}, where the checker says none can")
                if e is not None:
                    raise _Diverged(
                        f"{_call(name, args)} raises {_exception(e)} after step {last}, where the checker says it is not enabled"
                    )
        return f"no action is enabled after step {last}"

    def lasso(self, s: Any, verdict: Mapping[str, Any], steps: list[Any]) -> str:
        back = next((m for line in verdict.get("trace") or [] if (m := re.fullmatch(r"\s*back to state (\d+)", line))), None)
        if back is None:
            raise _NotConfirmed(f"the trace gives no loop: its {len(steps)} steps are replayed")
        k = int(back.group(1))
        target = steps[k - 1]["state"]
        for name in self.model.actions:
            for args in self.calls(s, name):
                after, _ = _attempt(s, name, args)
                if after is not None and self.differs(after, target) is None:
                    return f"the loop from state {k} is taken once, {_call(name, args)} closing it"
        if k == len(steps):
            return f"the steps, then stuttering in state {k}"
        raise _Diverged(f"no action takes the state after step {len(steps)} back to state {k}, where the checker loops")

    # -- actions, their arguments and guards ------------------------------------

    def calls(self, s: Any, name: str) -> Iterator[dict[str, Any]]:
        """Each argument list of the action's domains whose guard holds in ``s``."""
        action = self.spec.actions.get(name)
        if action is None or action.body is None:
            raise _NotConfirmed(f"{name} is not an action with a body: whether it can take a step is the checker's")
        domains = []
        for p in action.params:
            values = self.model.domains.get(f"{name}.{p.name}")
            if values is None:
                raise _NotConfirmed(f"no domain of {name}.{p.name}")
            domains.append([self.python(v) for v in values])
        for values in itertools.product(*domains):
            args = dict(zip((p.name for p in action.params), values, strict=True))
            guard = self.guard(s, name, args)
            if guard is None:
                raise _NotConfirmed(f"the guard of {name} uses a checker's primitive")
            if guard:
                yield args

    def params(self, name: str) -> dict[str, Any]:
        return typing.get_type_hints(getattr(self.cls, name), include_extras=True)

    def guard(self, s: Any, name: str, args: Mapping[str, Any]) -> bool | None:
        """Whether the action's ``Requires`` and its parameters' ``Where`` hold; None when a primitive is read."""
        hints = self.params(name)
        try:
            for k, v in args.items():
                if not all(w.predicate(v) for w in _metadata(hints.get(k), Where)):
                    return False
            for r in _metadata(hints.get("return"), Requires):
                names = list(inspect.signature(r.predicate).parameters)[1:]
                if not r.predicate(s, **{p: args[p] for p in names if p in args}):
                    return False
        except NotImplementedError:
            return None
        return True

    # -- values ---------------------------------------------------------------

    def decode(self, v: Any, hint: Any) -> Any:
        """An IR value (docs/ir.md §2) as the Python value of type ``hint``.

        A string that names a model value of the model, where ``hint`` is not
        ``str``, is that model value: an ITF trace gives one by its name.
        """
        if isinstance(v, str) and v in self.named and _shape(hint, "str")[0] is not str:
            return self.python(self.named[v])
        if not isinstance(v, dict):
            return v
        ((kind, x),) = v.items()
        if kind == "model":
            return self.sort(x[0])(x[1])
        origin, args = _shape(hint, kind)
        if kind == "seq":
            items = [self.decode(i, args[0] if args else None) for i in x]
            return items if origin is list else tuple(items)
        if kind == "tuple":
            return tuple(self.decode(i, args[j] if j < len(args) else None) for j, i in enumerate(x))
        if kind == "set":
            items = [self.decode(i, args[0] if args else None) for i in x]
            return set(items) if origin is set else frozenset(items)
        if kind == "map":
            k, val = (args[0], args[1]) if len(args) == 2 else (None, None)
            return {self.decode(a, k): self.decode(b, val) for a, b in x}
        raise _NotConfirmed(f"the value {v} has no Python form")

    def python(self, v: Any) -> Any:
        """A value the front-end read from source as the value Python has."""
        if isinstance(v, ModelValueRef):
            return self.sort(v.sort)(v.name)
        if isinstance(v, FunctionValue):
            return {self.python(a): self.python(b) for a, b in v.items}
        if isinstance(v, frozenset):
            return frozenset(map(self.python, v))
        if isinstance(v, tuple):
            return tuple(map(self.python, v))
        return v

    def sort(self, name: str) -> type[ModelValue]:
        """The ``ModelValue`` subclass a sort names, by its name."""
        short = name.rpartition(".")[2]
        found = getattr(self.module, short, None)
        if isinstance(found, type) and issubclass(found, ModelValue):
            return found
        todo: list[type[ModelValue]] = [ModelValue]
        while todo:
            c = todo.pop()
            if c.__name__ == short:
                return c
            todo.extend(c.__subclasses__())
        raise _NotConfirmed(f"no model value sort {name}")


def _shape(hint: Any, kind: str) -> tuple[Any, tuple[Any, ...]]:
    """The origin and arguments of ``hint``, or of the member of its union that holds a ``kind`` value."""
    while typing.get_origin(hint) is typing.Annotated:
        hint = hint.__origin__
    members = typing.get_args(hint) if typing.get_origin(hint) in (Union, types.UnionType) else (hint,)
    fits = {"seq": (list, tuple), "tuple": (tuple,), "set": (set, frozenset), "map": (dict,), "str": (str,)}.get(kind, ())
    for m in members:
        origin = typing.get_origin(m) or m
        if origin in fits:
            return origin, typing.get_args(m)
    return None, ()


def _named(values: Iterable[Any]) -> dict[str, ModelValueRef]:
    """Each model value in ``values``, by its name."""
    found, todo = {}, list(values)
    while todo:
        v = todo.pop()
        if isinstance(v, ModelValueRef):
            found[v.name] = v
        elif isinstance(v, FunctionValue):
            todo.extend(itertools.chain(*v.items))
        elif isinstance(v, (frozenset, tuple)):
            todo.extend(v)
    return found


def _metadata(hint: Any, of: type) -> list[Any]:
    return [m for m in getattr(hint, "__metadata__", ()) if isinstance(m, of)]


def _attempt(s: Any, name: str, args: Mapping[str, Any]) -> tuple[Any, Exception | None]:
    """Call the action on a copy of ``s``: the copy after the step, or None and the failure, None too for a refusal."""
    t = copy.deepcopy(s)
    try:
        getattr(t, name)(**args)
    except Exception as e:
        return None, None if _refused(e) else e
    return t, None


def _refused(e: BaseException) -> bool:
    """Whether a ``raise`` statement raised ``e``: the call refused, and the step is not taken."""
    tb = e.__traceback__
    while tb is not None and tb.tb_next is not None:
        tb = tb.tb_next
    if tb is None:
        return False
    file = tb.tb_frame.f_code.co_filename
    linecache.checkcache(file)
    return linecache.getline(file, tb.tb_lineno).lstrip().startswith("raise")


def _call(name: str, args: Mapping[str, Any]) -> str:
    return f"{name}({', '.join(f'{k}={v!r}' for k, v in args.items())})"


def _exception(e: BaseException) -> str:
    return f"{type(e).__name__}: {e}" if str(e) else type(e).__name__
