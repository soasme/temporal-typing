"""Blood expressions and statements as Temporal IR (docs/ir.md §6, §7), with Blood's meaning.

An integer has its type's bounds: `+`, `-`, `*` and unary `-` trap past them, as Blood's
checked arithmetic does, and `/` and `%` truncate and trap on zero. `x.to_u8()` and the like wrap.
A construct outside what is read here is refused as `unsupported`, never read as something else.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol

from .tys import BOOL, INT, INTS, STR, UNIT, Ty


class Refuse(Exception):
    """A construct this front-end does not read: its diagnostic code, place and message."""

    def __init__(self, code: str, span: list[int], message: str) -> None:
        super().__init__(message)
        self.code = code
        self.span = span
        self.message = message


@dataclass
class Scope:
    """What a name means where an expression stands."""

    state: str | None = None
    fields: dict[str, tuple[Ty, str]] = field(default_factory=dict)
    params: dict[str, Ty] = field(default_factory=dict)
    locals: dict[str, Ty] = field(default_factory=dict)
    ns: str = ""
    returns: Ty = UNIT
    result: str | None = None


class Routines(Protocol):
    """What the program around an expression knows: its types, constants and functions."""

    def ty(self, node: dict, ns: str) -> Ty: ...
    def constant(self, name: str, ns: str) -> tuple[dict, Ty] | None: ...
    def call(self, name: str, ns: str, span: list[int]) -> tuple[dict, list[tuple[str, Ty]], Ty]: ...


def span(node: dict) -> list[int]:
    return node.get("span") or [0, 0]


def int_literal(text: str) -> tuple[int, str]:
    """The value and type suffix of an integer literal, `0xFF`, `1_000u64`."""
    body = text.replace("_", "")
    for suffix in INTS:
        if body.endswith(suffix) and not body.startswith(("0x", "0X")) or body.endswith(suffix) and suffix[0] == "i":
            return int(body[: -len(suffix)], 0), suffix
    return int(body, 0), ""


def lit(value: object) -> dict:
    return {"k": "lit", "v": value}


def op(name: str, *args: dict, rng: list[int] | None = None) -> dict:
    out: dict = {"k": "op", "op": name, "args": list(args)}
    if rng is not None:
        out["range"] = rng
    return out


def dotted(e: dict) -> str | None:
    """`a.b.c` of a path and the fields read from it, else none."""
    if e["k"] == "Path":
        return e["name"]
    if e["k"] == "Field":
        base = dotted(e["base"])
        return None if base is None else f"{base}.{e['name']}"
    return None


ARITH = {"Add": "int.add", "Sub": "int.sub", "Mul": "int.mul"}
COMPARE = {"Lt": "int.lt", "Le": "int.le", "Gt": "int.gt", "Ge": "int.ge"}
CONVERT = {f"to_{n}": n for n in INTS}
TEMPORAL = {"always": "always", "eventually": "eventually"}


class Lower:
    """Expressions and statements of one program, as IR."""

    def __init__(self, program: Routines) -> None:
        self.p = program

    # ------------------------------------------------------------------ expressions

    def expr(self, e: dict, sc: Scope, want: Ty | None = None) -> tuple[dict, Ty]:
        """The IR of `e` and its type; `want` gives an integer literal its type."""
        match e["k"]:
            case "Lit":
                return self.literal(e, want)
            case "Path":
                return self.path(e, sc)
            case "Unary":
                return self.unary(e, sc, want)
            case "Binary":
                return self.binary(e, sc, want)
            case "Field":
                return self.field(e, sc)
            case "Call":
                return self.call(e, sc, want)
            case "DotCall":
                return self.dot_call(e, sc, want)
            case "Index":
                base, ty = self.expr(e["base"], sc)
                if ty.kind != "vec":
                    raise Refuse("unsupported", span(e), "only a Vec is indexed")
                index, _ = self.expr(e["index"], sc, Ty("int", "u64"))
                return op("seq.at", base, index), ty.args[0]
            case "If":
                return self.if_expr(e, sc, want)
            case "Block":
                return self.block_expr(e, sc, want)
            case "Let":
                return self.let_expr(e, sc, want)
            case "Tuple":
                items = [self.expr(i, sc) for i in e["items"]]
                return {"k": "tuple", "items": [i for i, _ in items]}, Ty("tuple", args=tuple(t for _, t in items))
            case "List":
                want_item = want.args[0] if want is not None and want.kind == "vec" else None
                items = [self.expr(i, sc, want_item) for i in e["items"]]
                ty = items[0][1] if items else (want_item or INT)
                return {"k": "seq", "items": [i for i, _ in items]}, Ty("vec", "Vec", (ty,))
        raise Refuse("unsupported", span(e), f"{e['k']} is not supported in an expression")

    def literal(self, e: dict, want: Ty | None) -> tuple[dict, Ty]:
        text = e["spelling"]
        if text in ("true", "false"):
            return lit(text == "true"), BOOL
        if text.startswith('"'):
            return lit(text[1:-1]), STR
        try:
            value, suffix = int_literal(text)
        except ValueError:
            raise Refuse("unsupported", span(e), f"the literal {text} is not supported") from None
        ty = Ty("int", suffix) if suffix else (want if want is not None and want.is_int else INT)
        return lit(value), ty

    def path(self, e: dict, sc: Scope) -> tuple[dict, Ty]:
        name = e["name"]
        if name in ("true", "false"):
            return lit(name == "true"), BOOL
        if name == sc.result:
            return {"k": "result"}, sc.returns
        if name in sc.locals:
            return {"k": "local", "name": name}, sc.locals[name]
        if name in sc.params:
            return {"k": "param", "name": name}, sc.params[name]
        found = self.p.constant(name, sc.ns)
        if found is not None:
            return found
        raise Refuse("unknown-name", span(e), f"{name} is not bound here")

    def unary(self, e: dict, sc: Scope, want: Ty | None) -> tuple[dict, Ty]:
        match e["op"]:
            case "Not":
                arg, ty = self.expr(e["operand"], sc)
                self.need(ty, BOOL, e)
                return op("not", arg), BOOL
            case "Neg":
                arg, ty = self.expr(e["operand"], sc, want)
                self.need_int(ty, e)
                if arg["k"] == "lit":
                    return lit(-arg["v"]), ty
                return op("int.neg", arg, rng=ty.range()), ty
        raise Refuse("unsupported", span(e), f"the operator {e['op']} is not supported")

    def binary(self, e: dict, sc: Scope, want: Ty | None) -> tuple[dict, Ty]:
        o = e["op"]
        if o in ("And", "Or"):
            a, ta = self.expr(e["lhs"], sc)
            b, tb = self.expr(e["rhs"], sc)
            self.need(ta, BOOL, e["lhs"])
            self.need(tb, BOOL, e["rhs"])
            return op(o.lower(), a, b), BOOL
        if o in ("Eq", "Ne"):
            a, b, ty = self.pair(e, sc, None)
            return op(o.lower(), a, b), BOOL
        if o in COMPARE:
            a, b, ty = self.pair(e, sc, None)
            self.need_int(ty, e)
            return op(COMPARE[o], a, b), BOOL
        if o in ARITH or o in ("Div", "Rem"):
            a, b, ty = self.pair(e, sc, want)
            self.need_int(ty, e)
            name = ARITH.get(o) or ("int.div_trunc" if o == "Div" else "int.rem_trunc")
            return op(name, a, b, rng=ty.range()), ty
        raise Refuse("unsupported", span(e), f"the operator {o} is not supported")

    def pair(self, e: dict, sc: Scope, want: Ty | None) -> tuple[dict, dict, Ty]:
        """Both operands of an operator, an untyped literal taking the other's type."""
        a, ta = self.expr(e["lhs"], sc, want)
        b, tb = self.expr(e["rhs"], sc, ta if ta.name else want)
        if ta.is_int and not ta.name and tb.is_int:
            a, ta = self.expr(e["lhs"], sc, tb)
        if ta.is_int and tb.is_int:
            if ta.name and tb.name and ta.name != tb.name:
                raise Refuse("unsupported", span(e), f"{ta.name} and {tb.name} are not the same integer type")
            return a, b, ta if ta.name else tb
        if ta.kind != tb.kind:
            raise Refuse("unsupported", span(e), f"{ta.kind} and {tb.kind} are not the same type")
        return a, b, ta

    def field(self, e: dict, sc: Scope) -> tuple[dict, Ty]:
        base, name = e["base"], e["name"]
        root = dotted(base)
        if root is not None and not self.is_value(root.partition(".")[0], sc):
            found = self.p.constant(f"{root}.{name}", sc.ns)
            if found is None:
                raise Refuse("unknown-name", span(e), f"{root}.{name} is not bound here")
            return found
        if base["k"] == "Path" and base["name"] == sc.state:
            if name not in sc.fields:
                raise Refuse("unknown-name", span(e), f"the specification has no field {name}")
            ty, role = sc.fields[name]
            return {
                "k": "const" if role == "constant" else "var",
                **({"name": name} if role == "constant" else {"name": name, "primed": False}),
            }, ty
        value, ty = self.expr(base, sc)
        if ty.kind == "tuple" and name.isdigit() and int(name) < len(ty.args):
            return op("tuple.get", value, lit(int(name))), ty.args[int(name)]
        raise Refuse("unsupported", span(e), f"the field {name} is not read here")

    def call(self, e: dict, sc: Scope, want: Ty | None) -> tuple[dict, Ty]:
        callee = e["callee"]
        name = dotted(callee)
        if name is None:
            raise Refuse("unsupported", span(e), "only a function named is called")
        return self.named_call(name, [a["value"] for a in e["args"]], e, sc, want)

    def named_call(self, name: str, args: list[dict], e: dict, sc: Scope, want: Ty | None) -> tuple[dict, Ty]:
        if name.startswith("tt."):
            return self.temporal(name[3:], args, e, sc)
        if name in ("std.num.min", "std.num.max"):
            a, b, ty = self.pair({"lhs": args[0], "rhs": args[1], "span": e.get("span")}, sc, want)
            self.need_int(ty, e)
            return op("int." + name[-3:], a, b), ty
        if name == "std.num.clamp":
            x, lo, ty = self.pair({"lhs": args[0], "rhs": args[1], "span": e.get("span")}, sc, want)
            hi, _ = self.expr(args[2], sc, ty)
            self.need_int(ty, e)
            return op("int.max", lo, op("int.min", x, hi)), ty
        ref, params, returns = self.p.call(name, sc.ns, span(e))
        if len(args) != len(params):
            raise Refuse("bad-arity", span(e), f"{name} takes {len(params)} arguments, not {len(args)}")
        if ref.get("operator"):
            if args[0]["k"] != "Path" or args[0]["name"] != sc.state:
                raise Refuse("unsupported", span(args[0]), "an operator of the specification is applied to its state")
            args, params = args[1:], params[1:]
        lowered = [self.expr(a, sc, t)[0] for a, (_, t) in zip(args, params, strict=True)]
        return {"k": "apply", **ref, "args": lowered}, returns

    def temporal(self, name: str, args: list[dict], e: dict, sc: Scope) -> tuple[dict, Ty]:
        n = {"prime": 1, "unchanged": 1, "enabled": 1, "always": 1, "eventually": 1, "leads_to": 2}.get(name)
        if name in ("weak_fairness", "strong_fairness"):
            n = 1
        if n is None:
            raise Refuse("unknown-name", span(e), f"tt has no {name}")
        if len(args) != n:
            raise Refuse("bad-arity", span(e), f"tt.{name} takes {n} argument{'s' if n > 1 else ''}, not {len(args)}")
        if name in ("enabled", "weak_fairness", "strong_fairness"):
            lit_name = args[0]
            if lit_name["k"] != "Lit" or not lit_name["spelling"].startswith('"'):
                raise Refuse("bad-clause", span(lit_name), f"tt.{name} takes the name of an action as a string")
            action = lit_name["spelling"][1:-1]
            if name == "enabled":
                return {"k": "enabled", "action": action, "args": []}, BOOL
            return {"k": "fair", "strong": name == "strong_fairness", "action": action, "args": []}, BOOL
        lowered = [self.expr(a, sc) for a in args]
        match name:
            case "prime":
                return {"k": "prime", "arg": lowered[0][0]}, lowered[0][1]
            case "unchanged":
                return {"k": "unchanged", "args": [lowered[0][0]]}, BOOL
            case "leads_to":
                return {"k": "leads_to", "args": [a for a, _ in lowered]}, BOOL
        return {"k": TEMPORAL[name], "arg": lowered[0][0]}, BOOL

    def is_value(self, name: str, sc: Scope) -> bool:
        return name == sc.state or name in sc.locals or name in sc.params

    def dot_call(self, e: dict, sc: Scope, want: Ty | None) -> tuple[dict, Ty]:
        m = e["member"]
        args = [a["value"] for a in e["args"]]
        root = dotted(e["recv"])
        if root is not None and not self.is_value(root.partition(".")[0], sc):
            return self.named_call(f"{root}.{m}", args, e, sc, want)
        recv, ty = self.expr(e["recv"], sc)
        if ty.is_int and m in CONVERT and not args:
            return op("int.wrap", recv, rng=Ty("int", CONVERT[m]).range()), Ty("int", CONVERT[m])
        if ty.kind == "vec":
            if m == "len" and not args:
                return op("seq.len", recv), Ty("int", "u64")
            if m == "contains" and len(args) == 1:
                return op("seq.contains", recv, self.expr(args[0], sc, ty.args[0])[0]), BOOL
            if m == "is_empty" and not args:
                return op("eq", op("seq.len", recv), lit(0)), BOOL
        raise Refuse("unsupported", span(e), f"the method {m} is not supported")

    def if_expr(self, e: dict, sc: Scope, want: Ty | None) -> tuple[dict, Ty]:
        if e["else_branch"] is None:
            raise Refuse("unsupported", span(e), "an if without an else has no value")
        cond, tc = self.expr(e["cond"], sc)
        self.need(tc, BOOL, e["cond"])
        a, ta = self.expr(e["then_branch"], sc, want)
        b, tb = self.expr(e["else_branch"], sc, ta if ta.name else want)
        if ta.is_int and not ta.name and tb.is_int:
            a, ta = self.expr(e["then_branch"], sc, tb)
        return {"k": "if", "cond": cond, "then": a, "else": b}, ta if ta.name or not tb.name else tb

    def block_expr(self, e: dict, sc: Scope, want: Ty | None) -> tuple[dict, Ty]:
        if e["stmts"] or e["tail"] is None:
            raise Refuse("unsupported", span(e), "a block that is a value holds only let and one expression")
        return self.expr(e["tail"], sc, want)

    def let_expr(self, e: dict, sc: Scope, want: Ty | None) -> tuple[dict, Ty]:
        declared = self.p.ty(e["ty"], sc.ns) if e["ty"] is not None else None
        value, ty = self.expr(e["value"], sc, declared)
        ty = declared or ty
        inner = Scope(sc.state, sc.fields, sc.params, {**sc.locals, e["name"]: ty}, sc.ns, sc.returns, sc.result)
        body, bty = self.expr(e["body"], inner, want)
        return {"k": "let", "name": e["name"], "value": value, "body": body}, bty

    # ------------------------------------------------------------------ statements

    def body(self, e: dict, sc: Scope) -> list[dict]:
        """The statements of a function body; its value, if it has one, is returned."""
        out = self.stmts(e, sc, tail=True)
        return out

    def stmts(self, e: dict, sc: Scope, tail: bool = False) -> list[dict]:
        match e["k"]:
            case "Block":
                out: list[dict] = []
                for s in e["stmts"]:
                    out += self.stmts(s, sc)
                if e["tail"] is not None:
                    out += self.stmts(e["tail"], sc, tail)
                return out
            case "Let":
                declared = self.p.ty(e["ty"], sc.ns) if e["ty"] is not None else None
                value, ty = self.expr(e["value"], sc, declared)
                sc.locals[e["name"]] = declared or ty
                return [{"k": "assign", "local": e["name"], "value": value}, *self.stmts(e["body"], sc, tail)]
            case "Assign":
                return [self.assign(e, sc)]
            case "If":
                cond, tc = self.expr(e["cond"], sc)
                self.need(tc, BOOL, e["cond"])
                other = self.stmts(e["else_branch"], sc, tail) if e["else_branch"] is not None else []
                return [{"k": "if", "cond": cond, "then": self.stmts(e["then_branch"], sc, tail), "else": other}]
            case "Assert":
                cond, tc = self.expr(e["cond"], sc)
                self.need(tc, BOOL, e["cond"])
                return [{"k": "assert", "cond": cond, "at": e.get("span")}]
            case "While":
                cond, tc = self.expr(e["cond"], sc)
                self.need(tc, BOOL, e["cond"])
                return [{"k": "while", "cond": cond, "body": self.stmts(e["body"], sc)}]
            case "For":
                return [self.loop(e, sc)]
            case "Break" if e["value"] is None:
                return [{"k": "break"}]
            case "DotCall":
                return self.vec_statement(e, sc)
            case "Return":
                if e["value"] is None:
                    return [{"k": "return"}]
                value, _ = self.expr(e["value"], sc, sc.returns)
                return [{"k": "return", "value": value}]
            case "Tuple" if not e["items"]:
                return []
        if tail and sc.returns != UNIT:
            value, _ = self.expr(e, sc, sc.returns)
            return [{"k": "return", "value": value}]
        raise Refuse("unsupported", span(e), f"{e['k']} is not supported as a statement")

    def loop(self, e: dict, sc: Scope) -> dict:
        if e["pat"]["k"] != "Name" or e["otherwise"] is not None:
            raise Refuse("unsupported", span(e), "a for names the element it binds and has no else")
        start, ts = self.expr(e["start"], sc, Ty("int", "u64") if e["end"] is not None else None)
        name = e["pat"]["path"]
        if e["end"] is not None:
            end, te = self.expr(e["end"], sc, ts)
            if ts.is_int and not ts.name:
                start, ts = self.expr(e["start"], sc, te)
            self.need_int(ts, e["start"])
            over, elem = op("seq.range", start, end), Ty("int", ts.name or te.name)
        elif ts.kind == "vec":
            over, elem = start, ts.args[0]
        else:
            raise Refuse("unsupported", span(e["start"]), "a for walks a range or a Vec")
        sc.locals[name] = elem
        return {"k": "for", "var": name, "over": over, "body": self.stmts(e["body"], sc)}

    def vec_statement(self, e: dict, sc: Scope) -> list[dict]:
        """`xs.push(x)` and `xs.clear()` of a Vec held by the state or a local."""
        place = e["recv"]
        current, ty = self.expr(place, sc)
        args = [a["value"] for a in e["args"]]
        if ty.kind != "vec" or e["member"] not in ("push", "clear") or len(args) != (e["member"] == "push"):
            raise Refuse("unsupported", span(e), f"the method {e['member']} is not supported as a statement")
        value = op("seq.append", current, self.expr(args[0], sc, ty.args[0])[0]) if args else {"k": "seq", "items": []}
        return [self.store(place, value, sc)]

    def store(self, place: dict, value: dict, sc: Scope) -> dict:
        """The statement that makes `place`, a field of the state or a local, `value`."""
        if place["k"] == "Field" and place["base"]["k"] == "Path" and place["base"]["name"] == sc.state:
            name = place["name"]
            if name not in sc.fields:
                raise Refuse("unknown-name", span(place), f"the specification has no field {name}")
            if sc.fields[name][1] == "constant":
                raise Refuse("bad-write", span(place), f"{name} is a constant: a body does not assign it")
            return {"k": "assign", "var": name, "value": value}
        if place["k"] == "Path" and place["name"] in sc.locals:
            return {"k": "assign", "local": place["name"], "value": value}
        if place["k"] == "Index":
            base, ty = self.expr(place["base"], sc)
            index, _ = self.expr(place["index"], sc, Ty("int", "u64"))
            return self.store(place["base"], op("seq.set", base, index, value), sc)
        raise Refuse("unsupported", span(place), "only a field of the state, a local and an element of a Vec are assigned")

    def assign(self, e: dict, sc: Scope) -> dict:
        place = e["place"]
        return self.store(place, self.expr(e["value"], sc, self.expr(place, sc)[1])[0], sc)

    # ------------------------------------------------------------------ checks

    def need(self, got: Ty, want: Ty, at: dict) -> None:
        if got.kind != want.kind:
            raise Refuse("unsupported", span(at), f"{got.kind} where {want.kind} is needed")

    def need_int(self, got: Ty, at: dict) -> None:
        if not got.is_int:
            raise Refuse("unsupported", span(at), f"{got.kind} where an integer is needed")
