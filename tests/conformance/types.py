"""Annotations: each type, clause argument and union a checker cannot read, and the enums and literals it can."""

import enum
import math
import typing
from dataclasses import dataclass
from typing import Annotated, Generic, Literal, Optional, TypeVar, Union

from nowhere import elsewhere

from temporal_typing import Action, Constant, Pure, Requires, State, Where, spec

T = TypeVar("T")


class Shade(enum.Enum):
    pass


class Tone(Shade):
    DARK = 1
    LIGHT: int = 2

    def describe(self) -> str:
        return self.name


class Base:
    pass


class Left(Base):
    pass


class Right(Base):
    pass


class Both(Left, Right):
    pass


class Foreign(elsewhere):
    pass


class Box(Generic[T]):
    pass


def double(n: int) -> int:
    return n * 2


def starry(*xs: int) -> bool:
    return True


Alias = int
Unread = float  # E: unsupported
UnreadList = list[float]  # E: unsupported


@spec()
@dataclass
class Types:
    tone: State[Tone] = Tone.DARK
    keyword_where: State[Annotated[int, Where(predicate=lambda x: x >= 0)]] = 0
    described: State[Annotated[int, Where(lambda x: x >= 0, description="non-negative")]] = 0
    stray_keyword: State[Annotated[int, Where(lambda x: True, by=1)]] = 0  # E: bad-clause
    defaulted: State[Annotated[int, Where(lambda x=1: True)]] = 0  # E: unsupported
    starred: State[Annotated[int, Where(starry)]] = 0  # E: unsupported
    unresolved_where: State[Annotated[int, Where(elsewhere)]] = 0  # E: unresolved-import
    a_function: State[double] = 0  # E: unsupported
    a_call: State[double(1)] = 0  # E: unsupported
    unresolved: State[elsewhere] = 0  # E: unresolved-import
    a_module_value: State[math.pi] = 0  # E: unsupported
    alias_args: State[Alias[int]] = 0  # E: unsupported
    unread_alias: State[Unread] = 0
    unread_annotated: State[Annotated[float, Where(lambda x: x > 0)]] = 0  # E: unsupported
    optional_two: State[Optional[int, str]] = 0  # E: unsupported
    negative: State[Literal[-1, 0]] = 0
    literal_float: State[Literal[1.5]] = 0  # E: unsupported
    typing_list: State[typing.List[int]] = ()
    typing_protocol: State[typing.Protocol] = 0  # E: unsupported
    typing_any: State[typing.Any] = 0  # E: unsupported
    bare_where: State[Annotated[int, Where]] = 0  # E: bad-clause
    other_metadata: State[Annotated[int, "a note"]] = 0
    role_in_union: State[Union[Constant[int], str]] = 0  # E: role-conflict
    unread_member: State[Union[float, int]] = 0  # E: unsupported
    empty_union: State[Union[()]] = 0  # E: unsupported
    dict_one: State[dict[int]] = 0  # E: unsupported
    set_two: State[set[int, str]] = 0  # E: unsupported
    bad_string: State["(("] = 0  # E: unsupported
    no_literal: State[Literal[()]] = 0  # E: unsupported
    unread_list: State[UnreadList] = ()
    unread_annotated_list: State[Annotated[list[float], Where(lambda x: True)]] = ()  # E: unsupported
    unread_list_member: State[Union[list[float], int]] = 0  # E: unsupported
    pure_state: Pure[State[int]] = 0  # E: role-conflict

    def varargs(self, *ks: int) -> Annotated[None, Action()]:  # E: unsupported
        pass

    def quoted(self) -> "Annotated[None, Action()]":
        self.tone = Tone.LIGHT

    def broken_quote(self) -> "Annotated[None, (":
        pass

    def params(
        self,
        both: Both,  # E: unsupported
        foreign: Foreign,  # E: unsupported
        box: Box[int],  # E: unsupported
        role: State[int],  # E: role-conflict
        clause: Annotated[int, Requires(lambda s: True)],  # E: misplaced-clause
    ) -> Annotated[None, Action()]:
        pass
