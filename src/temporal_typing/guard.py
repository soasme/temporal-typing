"""A runtime guard: a specification's clauses, checked on the real calls of its code.

    from temporal_typing.guard import guard

    with guard(BankAccount, clamp):
        account.withdraw(5)

Inside the block, each call of a guarded class's action is checked as
docs/semantics.md says. Before it: each parameter's ``Where`` and each
``Requires``; where one is false, the call is not made. After it: the
action's predicate, ``Ensures``, the result's ``Where``, ``Modifies``, each
``Invariant`` and variable's ``Where``, and each ``ActionInvariant``. A
``raise`` in the body refuses the call, and must leave the state as it was;
any other error or a failed ``assert`` is a failure. Each call of a guarded
contract function is checked against its ``Requires`` and parameters'
``Where`` before, and its ``Ensures`` and the result's ``Where`` after. A
function marked ``Opaque(json.loads)`` checks the calls made through a
module's name for ``json.loads`` against its contract.

A clause that does not hold raises ``GuardError``, which names it, the call
and the state around it. Nothing is checked outside the block, and the
module is not imported unless used.
"""

from __future__ import annotations

import contextlib
import copy
import functools
import inspect
import sys
import threading
import types
from collections.abc import Callable, Generator
from typing import Any

from ._clauses import GuardError, Spec, _Action, _Refused, call, contract, fail_with, run, stands_for


@contextlib.contextmanager
def guard(*targets: Any) -> Generator[None]:
    """Check the clauses of ``targets`` on every call made inside the block.

    A target is a specification class (its actions with a body are
    checked), a contract function, or a module (each such class and
    function defined in it). The class's method and the function are
    replaced in place for the block, so every caller is checked, whatever
    name it imported them by.
    """
    patches = [patch for target in targets for patch in _patches(target)]
    undo: list[Callable[[], None]] = []
    try:
        for patch in patches:
            undo.append(patch())
        yield
    finally:
        for restore in reversed(undo):
            restore()


def _patches(target: Any, *, named: bool = True) -> list[Callable[[], Callable[[], None]]]:
    """For ``target``, each change the guard makes: applied, it gives the change that undoes it.

    A class a module defines with no action with a body, which has no code
    to check, is passed over; one named as a target is an error.
    """
    if isinstance(target, types.ModuleType):
        found = [
            patch
            for value in vars(target).values()
            if getattr(value, "__module__", None) == target.__name__ and _declares(value, "Action(", "Requires(", "Ensures(")
            for patch in _patches(value, named=False)
        ]
        if not found:
            raise TypeError(f"guard: the module {target.__name__} defines no specification class or contract function")
        return found
    if isinstance(target, type):
        spec = Spec(target)
        actions = [a for a in spec.actions.values() if a.has_body]
        if not actions and named:
            raise TypeError(f"guard: {target.__qualname__} has no action with a body")
        return [functools.partial(_patch_action, spec, a) for a in actions]
    if inspect.isfunction(target):
        if target.__closure__:
            raise TypeError(f"guard: {target.__qualname__} is not a module-level function")
        stood_for = stands_for(target)
        if stood_for is not None:
            return [functools.partial(_patch_stood_for, target, stood_for, contract(target))]
        return [functools.partial(_patch_function, target, contract(target))]
    raise TypeError(f"guard takes a specification class, a contract function or a module, not {target!r}")


def _declares(value: Any, *clauses: str) -> bool:
    """Whether a function's return type, or a method's of a class, names one of ``clauses``."""
    if isinstance(value, type):
        return any(_declares(f, *clauses) for k in value.__mro__ for f in vars(k).values())
    returns = str(inspect.get_annotations(value).get("return", "")) if inspect.isfunction(value) else ""
    return any(c in returns for c in clauses)


# ---------------------------------------------------------------------------
# Calls
# ---------------------------------------------------------------------------


class _Thread(threading.local):
    def __init__(self) -> None:
        self.evaluating = False  # a clause: what it calls is not checked
        self.running: set[int] = set()  # the objects whose action's body runs


_thread = _Thread()


@contextlib.contextmanager
def _evaluating(on: bool, running: Any = None) -> Generator[None]:
    """While the guard evaluates a clause, or not; ``running``, an object whose action's body runs."""
    was, added = _thread.evaluating, running is not None and id(running) not in _thread.running
    _thread.evaluating = on
    if added:
        _thread.running.add(id(running))
    try:
        yield
    finally:
        _thread.evaluating = was
        if added:
            _thread.running.discard(id(running))


def _fail(check: Any, *args: Any, context: str) -> Any:
    return fail_with(check, *args, context=context, error=GuardError)


def _checked(before: Callable[[], None], body: Callable[[], Any], after: Callable[[Any], None]) -> Any:
    """``body()``, checked ``before`` it and ``after`` of its result; a refused call's error raised as it was."""
    with _evaluating(True):
        before()
        try:
            result = body()
        except _Refused as r:
            refused = r.error
        else:
            after(result)
            return result
    raise refused


def _bind(original: Any, args: tuple[Any, ...], kwargs: dict[str, Any]) -> dict[str, Any]:
    bound = inspect.signature(original).bind(*args, **kwargs)
    bound.apply_defaults()
    return dict(bound.arguments)


def _patch_action(spec: Spec, action: _Action) -> Callable[[], None]:
    cls = spec.cls
    original = getattr(cls, action.name)
    owned = action.name in vars(cls)
    first = next(iter(inspect.signature(original).parameters))

    @functools.wraps(original)
    def checked(obj: Any, *args: Any, **kwargs: Any) -> Any:
        if _thread.evaluating:
            return original(obj, *args, **kwargs)
        names = _bind(original, (obj, *args), kwargs)
        del names[first]
        label = call(action.name, names)

        def code() -> Any:
            with _evaluating(False, running=obj):
                return original(obj, *args, **kwargs)

        def before() -> None:
            _fail(action.check_call, obj, names, context=f"before {label}\n  state: {spec.show(obj)}")

        if id(obj) in _thread.running:  # an action another's body calls: its guard holds, and its step is that call's
            return _checked(before, code, lambda result: None)
        pre = copy.copy(obj)
        for v in spec.variables:
            if hasattr(obj, v):
                object.__setattr__(pre, v, copy.deepcopy(getattr(obj, v)))

        def after(result: Any) -> None:
            context = f"after {label}\n  before: {spec.show(pre)}\n  after:  {spec.show(obj)}"
            _fail(spec.check_step, pre, obj, action, names, result, context=context)

        return _checked(
            before,
            lambda: _fail(spec.take, pre, obj, action, names, code, context=f"in {label}\n  before: {spec.show(pre)}"),
            after,
        )

    setattr(cls, action.name, checked)

    def undo() -> None:
        if owned:
            setattr(cls, action.name, original)
        else:
            delattr(cls, action.name)

    return undo


def _patch_stood_for(stub: Any, target: Any, found: _Action) -> Callable[[], None]:
    """Check the calls of ``target`` against ``stub``'s contract: each loaded module's name for it becomes ``checked``.

    A function of a module the guard does not change the code of, as a
    builtin, is called by a module's name for it: ``json.loads``, or
    ``loads`` after ``from json import loads``.
    """
    checked = _checking(found, stub, target)
    names = []
    for module in list(sys.modules.values()):
        try:
            names.extend((module, k) for k, v in list(vars(module).items()) if v is target)
        except TypeError:  # an entry that is no module
            continue
    if not names:
        raise TypeError(f"guard: {stub.__qualname__} stands for {target!r}, which no module loaded holds")
    for module, k in names:
        setattr(module, k, checked)

    def undo() -> None:
        for module, k in names:
            setattr(module, k, target)

    return undo


def _patch_function(fn: Any, found: _Action) -> Callable[[], None]:
    """Check ``fn``'s calls: its code becomes a call of ``checked``, so every reference to it is checked."""
    saved = fn.__code__, fn.__defaults__, fn.__kwdefaults__
    original = types.FunctionType(fn.__code__, fn.__globals__, fn.__name__, fn.__defaults__, fn.__closure__)
    original.__kwdefaults__ = fn.__kwdefaults__
    checked = _checking(found, original, original)
    fn.__code__, fn.__defaults__, fn.__kwdefaults__ = _shim.__code__, None, {"__guard__": checked}

    def undo() -> None:
        fn.__code__, fn.__defaults__, fn.__kwdefaults__ = saved

    return undo


def _checking(found: _Action, signature: Any, original: Any) -> Callable[..., Any]:
    """A call of ``original``, checked against ``found``, its arguments named as ``signature``'s parameters."""

    def checked(*args: Any, **kwargs: Any) -> Any:
        if _thread.evaluating:
            return original(*args, **kwargs)
        names = _bind(signature, args, kwargs)
        label = call(found.name, names)

        def code() -> Any:
            with _evaluating(False):
                return original(*args, **kwargs)

        return _checked(
            lambda: _fail(found.check_call, None, names, context=f"before {label}"),
            lambda: _fail(run, found.name, code, context=f"in {label}"),
            lambda result: _fail(found.check_result, None, None, names, result, context=f"after {label}\n  result: {result!r}"),
        )

    return checked


def _shim(*args: Any, __guard__: Any, **kwargs: Any) -> Any:
    """The code a guarded function runs: its call, checked."""
    return __guard__(*args, **kwargs)


__all__ = ["GuardError", "guard"]
