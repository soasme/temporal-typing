"""Blood files as a Temporal IR document (docs/ir.md): specifications, models, diagnostics.

The compiler's parser gave the structure; what each declaration means is in
docs/languages/blood.md, and Blood's meaning for each construct is lower.py's.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .dump import Source, parse
from .lower import Lower, Refuse, Scope, dotted, int_literal, lit
from .tys import BOOL, INTS, STR, UNIT, Ty
from .tys import ir as ir_type

CLAUSES = ("assume", "init", "invariant", "action_invariant", "property", "fairness", "cover")
DIRECTIVES = {
    "struct": ("spec",),
    "field": ("constant", "ghost"),
    "fn": (*CLAUSES, "action", "step", "transition", "model"),
}
LEVELS = {  # what each clause may mention: state, prime, temporal
    "assume": (False, False, False),
    "init": (True, False, False),
    "invariant": (True, False, False),
    "cover": (True, False, False),
    "action_invariant": (True, True, False),
    "property": (True, True, True),
    "fairness": (True, True, True),
}


@dataclass
class Decl:
    """A top-level item with the doc directives written above it."""

    file: int
    node: dict
    ns: str
    directives: list[tuple[str, str, list[int]]] = field(default_factory=list)

    @property
    def name(self) -> str:
        return self.node["name"]

    @property
    def owner(self) -> str:
        """`T` of a companion `T.f`, else empty."""
        return self.name.rpartition(".")[0]

    @property
    def short(self) -> str:
        return self.name.rpartition(".")[2]

    @property
    def qual(self) -> str:
        return f"{self.ns}.{self.name}" if self.ns else self.name

    @property
    def kind(self) -> str:
        return self.node["kind"]["k"]

    def has(self, directive: str) -> bool:
        return any(d == directive for d, _, _ in self.directives)


@dataclass
class SpecInfo:
    decl: Decl
    fields: dict[str, tuple[Ty, str]]
    diags: list[int] = field(default_factory=list)
    clauses: list[dict] = field(default_factory=list)
    actions: list[dict] = field(default_factory=list)
    operators: dict[str, dict] = field(default_factory=dict)
    params: dict[str, list[tuple[str, Ty]]] = field(default_factory=dict)


def where(bind: str, expr: dict, at: list[int], description: str | None = None) -> dict:
    out = {"bind": bind, "expr": expr, "at": at}
    if description:
        out["description"] = description
    return out


def walk(node: object, visit) -> None:  # noqa: ANN001
    if isinstance(node, dict):
        visit(node)
        for v in node.values():
            walk(v, visit)
    elif isinstance(node, list):
        for v in node:
            walk(v, visit)


class Program:
    """The files read, and what is declared in them."""

    def __init__(self, sources: list[Source]) -> None:
        self.sources = sources
        self.files = [s.path for s in sources]
        self.diags: list[dict] = []
        self.decls: list[Decl] = []
        self.by_qual: dict[str, Decl] = {}
        self.enums: dict[str, list[tuple[str, list[Ty]]]] = {}
        self.specs: dict[str, SpecInfo] = {}
        self.lower = Lower(self)
        self.wanted: list[Decl] = []
        self.fdiags: dict[str, list[int]] = {}
        self.functions: dict[str, dict] = {}
        for i, src in enumerate(sources):
            self.add_file(i, src)

    # ------------------------------------------------------------------ reading files

    def located(self, body: list[dict] | None, file: int) -> list[dict] | None:
        """A body with the byte spans the lowering left as `at` turned into places."""

        def visit(n: dict) -> None:
            if len(n.get("at") or ()) == 2:
                n["at"] = self.at(file, n["at"])

        walk(body, visit)
        return body

    def at(self, file: int, span: list[int]) -> list[int]:
        line, col = self.sources[file].at(span[0])
        return [file, line, col]

    def report(self, code: str, file: int, span: list[int], message: str, severity: str = "error") -> int:
        self.diags.append({"code": code, "severity": severity, "at": self.at(file, span), "message": message})
        return len(self.diags) - 1

    def add_file(self, i: int, src: Source) -> None:
        tree = src.tree
        if tree.get("error"):
            e = tree["error"]
            self.report("syntax-error", i, [e["lo"], e["hi"]], e["message"])
            return
        docs: dict[int, list[dict]] = {}
        for d in tree["docs"]:
            docs.setdefault(d["target"], []).append(d)
        for item in tree["items"]:
            decl = Decl(i, item, item["ns"])
            decl.directives = self.directives(i, docs.get(item["head"], []), decl.kind)
            self.decls.append(decl)
            self.by_qual[decl.qual] = decl
            if decl.kind == "Struct":
                for f in item["kind"]["fields"]:
                    found = self.directives(i, docs.get(f["span"][0], []), "field")
                    f["directives"] = found

    def directives(self, file: int, docs: list[dict], kind: str) -> list[tuple[str, str, list[int]]]:
        out = []
        for d in docs:
            text = d["text"].removeprefix("///").strip()
            if not text.startswith("tt."):
                continue
            name, _, rest = text[3:].partition(" ")
            if name not in DIRECTIVES.get("fn" if kind == "Fn" else kind.lower(), ()):
                self.report(
                    "misplaced-clause" if any(name in v for v in DIRECTIVES.values()) else "bad-clause",
                    file,
                    d["span"],
                    f"tt.{name} does not belong on a {kind.lower()}"
                    if kind != "Fn"
                    else f"tt.{name} is not a declaration of Temporal Typing",
                )
                continue
            out.append((name, rest.strip(), d["span"]))
        return out

    # ------------------------------------------------------------------ names and types (Routines)

    def resolve(self, name: str, ns: str) -> Decl | None:
        return self.by_qual.get(f"{ns}.{name}") or self.by_qual.get(name)

    def ty(self, node: dict, ns: str) -> Ty:
        k = node["k"]
        if k == "Unit":
            return UNIT
        if k == "Tuple":
            return Ty("tuple", args=tuple(self.ty(t, ns) for t in node["items"]))
        if k != "Path":
            raise Refuse("unsupported", node["span"], f"the type {k} is not supported")
        name, args = node["name"], node["args"]
        if name in INTS and not args:
            return Ty("int", name)
        if name == "bool":
            return BOOL
        if name == "str":
            return STR
        if name in ("Vec", "std.Vec") and len(args) == 1:
            return Ty("vec", "Vec", (self.ty(args[0], ns),))
        if name in ("Option", "std.Option") and len(args) == 1:
            return Ty("option", "Option", (self.ty(args[0], ns),))
        decl = self.resolve(name, ns)
        if decl is not None and not args:
            match decl.kind:
                case "Enum":
                    self.enum(decl)
                    return Ty("enum", decl.qual)
                case "Struct":
                    return Ty("struct", decl.qual)
                case "Alias":
                    base = self.ty(decl.node["kind"]["ty"], decl.ns)
                    rule = decl.node["kind"]["rule"]
                    wheres = (*base.wheres, (decl.qual, rule)) if rule is not None else base.wheres
                    return Ty(base.kind, base.name, base.args, decl.short, wheres)
        raise Refuse("unsupported", node["span"], f"the type {name} is not supported")

    def enum(self, decl: Decl) -> None:
        if decl.qual in self.enums:
            return
        self.enums[decl.qual] = []
        for v in decl.node["kind"]["variants"]:
            self.enums[decl.qual].append((v["name"], [self.ty(f["ty"], decl.ns) for f in v["fields"]]))

    def constant(self, name: str, ns: str) -> tuple[dict, Ty] | None:
        if name in ("true", "false"):
            return lit(name == "true"), BOOL
        enum, _, tag = name.rpartition(".")
        decl = self.resolve(enum, ns) if enum else None
        if decl is not None and decl.kind == "Enum":
            self.enum(decl)
            cases = dict(self.enums[decl.qual])
            if tag in cases and not cases[tag]:
                return {"k": "variant", "tag": tag, "of": []}, Ty("enum", decl.qual)
        decl = self.resolve(name, ns)
        if decl is not None and decl.kind == "Const":
            kind = decl.node["kind"]
            ty = self.ty(kind["ty"], decl.ns)
            return self.lower.expr(kind["value"], Scope(ns=decl.ns), ty)[0], ty
        return None

    def call(self, name: str, ns: str, span: list[int]) -> tuple[dict, list[tuple[str, Ty]], Ty]:
        decl = self.resolve(name, ns)
        if decl is None or decl.kind != "Fn":
            raise Refuse("unknown-name", span, f"{name} is not a function read here")
        params = [(p["name"], self.ty(p["ty"], decl.ns)) for p in decl.node["kind"]["params"]]
        ret = decl.node["kind"]["ret"]
        returns = self.ty(ret, decl.ns) if ret is not None else UNIT
        if decl.has("action") or decl.has("step") or any(decl.has(c) for c in CLAUSES):
            raise Refuse("misplaced-clause", span, f"{name} is a declaration: a predicate does not call it")
        spec = self.spec_of(decl)
        if spec is not None and not decl.directives:
            self.wanted.append(decl)
            return {"operator": decl.short}, params, returns
        if decl not in self.wanted:
            self.wanted.append(decl)
        return {"function": decl.qual}, params, returns

    def spec_of(self, decl: Decl) -> Decl | None:
        """The specification struct a function's first parameter is."""
        params = decl.node["kind"]["params"] if decl.kind == "Fn" else []
        if not params or params[0]["ty"]["k"] != "Path":
            return None
        target = self.resolve(params[0]["ty"]["name"], decl.ns)
        return target if target is not None and target.kind == "Struct" and target.has("spec") else None

    # ------------------------------------------------------------------ specifications

    def read_all(self) -> None:
        for d in self.decls:
            if d.kind == "Struct" and d.has("spec"):
                self.specs[d.qual] = self.read_spec(d)
        for info in self.specs.values():
            self.read_members(info)
        while self.wanted:
            self.read_routine(self.wanted.pop())

    def guard(self, sink: list[int], decl: Decl, what):  # noqa: ANN001
        """`what()`, or the diagnostic it is refused with, kept in `sink`."""
        try:
            return what()
        except Refuse as r:
            sink.append(self.report(r.code, decl.file, r.span, r.message))
            return None

    def read_spec(self, d: Decl) -> SpecInfo:
        info = SpecInfo(d, {})
        self.specs[d.qual] = info
        for f in d.node["kind"]["fields"]:
            roles = [n for n, _, _ in f["directives"]]
            if len(roles) > 1:
                info.diags.append(
                    self.report("role-conflict", d.file, f["span"], f"{f['name']} is both {roles[0]} and {roles[1]}")
                )
            ty = self.guard(info.diags, d, lambda f=f: self.ty(f["ty"], d.ns))
            if ty is not None:
                info.fields[f["name"]] = (ty, roles[0] if roles else "state")
        return info

    def field_ir(self, info: SpecInfo, f: dict) -> dict | None:
        d = info.decl
        ty, role = info.fields[f["name"]]
        out = {
            "name": f["name"],
            "type": ir_type(ty, self.enums),
            "ghost": role == "ghost",
            "wheres": self.wheres(info, d, ty, f["span"]),
            "at": self.at(d.file, f["span"]),
        }
        if f["default"] is not None:
            value = self.guard(info.diags, d, lambda: self.value(f["default"], ty))
            if value is not None:
                out["default"] = value
        return out

    def wheres(self, info: SpecInfo | None, d: Decl, ty: Ty, at: list[int]) -> list[dict]:
        out = []
        sink = info.diags if info is not None else self.fdiags.setdefault(d.qual, [])
        for qual, rule in ty.wheres:
            base = Ty(ty.kind, ty.name, ty.args)
            expr = self.guard(
                sink, d, lambda rule=rule, base=base: self.lower.expr(rule, Scope(locals={"self": base}, ns=d.ns), BOOL)[0]
            )
            if expr is not None:
                out.append(where("self", expr, self.at(d.file, at), qual.rpartition(".")[2]))
        return out

    def pred(self, info: SpecInfo, d: Decl, e: dict, kind: str, sc: Scope, description: str | None = None) -> dict | None:
        """A predicate of `kind`: its expression, with the level its kind allows."""

        def go() -> dict:
            expr, ty = self.lower.expr(e, sc, BOOL)
            if ty.kind != "bool":
                raise Refuse("bad-clause", e["span"], f"a {kind} is a bool, not {ty.kind}")
            self.level(expr, kind, e["span"])
            return {"expr": expr, "at": self.at(d.file, e["span"]), **({"description": description} if description else {})}

        return self.guard(info.diags, d, go)

    def level(self, expr: dict, kind: str, span: list[int]) -> None:
        state, prime, temporal = LEVELS.get(kind, (True, True, False))
        seen = {"var": False, "prime": False, "temporal": False}

        def visit(n: dict) -> None:
            k = n.get("k")
            seen["var"] |= k == "var"
            seen["prime"] |= k in ("prime", "unchanged", "enabled")
            seen["temporal"] |= k in ("always", "eventually", "leads_to", "fair")

        walk(expr, visit)
        for what, seen_it, allowed in (
            ("a variable", seen["var"], state),
            ("prime", seen["prime"], prime),
            ("a temporal operator", seen["temporal"], temporal),
        ):
            if seen_it and not allowed:
                raise Refuse(
                    "level-error", span, f"{what} is above {'an' if kind[0] in 'ai' else 'a'} {kind.replace('_', ' ')}'s level"
                )

    def read_members(self, info: SpecInfo) -> None:
        d = info.decl
        for m in self.decls:
            if m.kind != "Fn" or self.spec_of(m) is not d:
                continue
            for name, rest, _ in m.directives:
                if name == "model":
                    continue
                if name in ("action", "step"):
                    a = self.guard(info.diags, m, lambda m=m, name=name: self.action(info, m, name == "step"))
                    if a is not None:
                        info.actions.append(a)
                elif name in CLAUSES:
                    self.clause(info, m, name, rest)
        for m in self.decls:
            if m.kind == "Fn" and self.spec_of(m) is d:
                for name, rest, _ in m.directives:
                    if name == "transition":
                        self.guard(info.diags, m, lambda m=m, rest=rest: self.transition(info, m, rest))

    def state_scope(self, info: SpecInfo, m: Decl) -> Scope:
        params = m.node["kind"]["params"]
        return Scope(state=params[0]["name"], fields=info.fields, ns=m.ns)

    def clause(self, info: SpecInfo, m: Decl, kind: str, description: str) -> None:
        params = m.node["kind"]["params"]
        if len(params) != 1:
            info.diags.append(
                self.report(
                    "bad-binding",
                    m.file,
                    m.node["span"],
                    f"{'an' if kind[0] in 'ai' else 'a'} {kind.replace('_', ' ')} takes the state alone",
                )
            )
            return
        if any(c["name"] == m.short for c in info.clauses):
            info.diags.append(self.report("duplicate-clause", m.file, m.node["span"], f"{m.short} is declared twice"))
            return
        body = m.node["kind"]["body"]
        p = self.pred(info, m, body, kind, self.state_scope(info, m), description or None)
        if p is not None:
            info.clauses.append({"kind": kind, "name": m.short, "pred": p})

    def signature(self, info: SpecInfo, m: Decl) -> tuple[Scope, list[dict], Ty]:
        """The scope of a function of the state, its parameters after the state, and its result."""
        kind = m.node["kind"]
        if not kind["params"]:
            raise Refuse("bad-binding", m.node["span"], f"{m.short} takes the state first")
        sc = self.state_scope(info, m)
        plist = []
        for p in kind["params"][1:]:
            ty = self.ty(p["ty"], m.ns)
            sc.params[p["name"]] = ty
            plist.append({"name": p["name"], "type": ir_type(ty, self.enums), "wheres": self.wheres(info, m, ty, p["span"])})
        sc.returns = self.ty(kind["ret"], m.ns) if kind["ret"] is not None else UNIT
        return sc, plist, sc.returns

    def action(self, info: SpecInfo, m: Decl, step: bool) -> dict:
        kind = m.node["kind"]
        if any(a["name"] == m.short for a in info.actions):
            raise Refuse("duplicate-clause", m.node["span"], f"{m.short} is declared twice")
        sc, plist, ret = self.signature(info, m)
        requires = []
        ensures = []
        for c in m.node["contracts"]:
            if not c["promise"]:
                p = self.pred(info, m, c["cond"], "invariant", sc)
                if p is not None:
                    requires.append(p)
                continue
            ensures.append(self.ensures(info, m, c["cond"], sc))
        out: dict = {
            "name": m.short,
            "params": plist,
            "returns": ir_type(ret, self.enums),
            "return_wheres": self.wheres(info, m, ret, m.node["span"]),
            "requires": requires,
            "pred": None,
            "ensures": [e for e in ensures if e is not None],
            "frame": [],
            "body": None,
            "at": self.at(m.file, m.node["span"]),
        }
        if step:
            if ret.kind != "bool":
                raise Refuse("bad-clause", m.node["span"], "a step function returns bool: its transition")
            out["returns"] = ir_type(UNIT, self.enums)
            out["return_wheres"] = []
            out["pred"] = self.pred(info, m, kind["body"], "action_invariant", sc)
            if out["pred"] is None:
                raise Refuse("bad-clause", m.node["span"], f"the transition of {m.short} is not read")
        else:
            out["body"] = self.located(self.lower.body(kind["body"], sc), m.file)
        out["frame"] = self.frame(info, out)
        return out

    def ensures(self, info: SpecInfo | None, m: Decl, cond: dict, sc: Scope) -> dict | None:
        """`ensures { result => cond }`: Blood checks it after the body, so it may not read the state as it was."""

        def go() -> dict:
            if cond["k"] != "Closure" or len(cond["params"]) != 1:
                raise Refuse("bad-clause", cond["span"], "ensures is written ensures { result => condition }")
            inner = Scope(sc.state, sc.fields, sc.params, sc.locals, sc.ns, sc.returns, cond["params"][0]["name"])
            expr, ty = self.lower.expr(cond["body"], inner, BOOL)
            if ty.kind != "bool":
                raise Refuse("bad-clause", cond["span"], f"an ensures is a bool, not {ty.kind}")
            self.level(expr, "ensures", cond["span"])

            def unprimed(n: object, under: bool = False) -> None:
                if isinstance(n, dict):
                    if n.get("k") == "var" and not under:
                        raise Refuse(
                            "unsupported",
                            cond["span"],
                            "Blood checks ensures after the body: read the state as tt.prime(s.x), or state it in a tt.transition",
                        )
                    for v in n.values():
                        unprimed(v, under or n.get("k") == "prime")
                elif isinstance(n, list):
                    for v in n:
                        unprimed(v, under)

            unprimed(expr)
            return {"expr": expr, "at": self.at(m.file, cond["span"])}

        return self.guard(info.diags if info is not None else self.fdiags.setdefault(m.qual, []), m, go)

    def transition(self, info: SpecInfo, m: Decl, target: str) -> None:
        """`tt.transition a`: the function is the predicate the body of the action `a` conforms to."""
        action = next((a for a in info.actions if a["name"] == target), None)
        if action is None or action["body"] is None:
            raise Refuse("unknown-name", m.node["span"], f"{target} is no action with a body")
        if action["pred"] is not None:
            raise Refuse("duplicate-clause", m.node["span"], f"{target} has a transition already")
        sc, plist, ret = self.signature(info, m)
        if [p["name"] for p in plist] != [p["name"] for p in action["params"]] or ret.kind != "bool":
            raise Refuse(
                "bad-binding",
                m.node["span"],
                f"a transition of {target} takes the state and {target}'s parameters, and returns bool",
            )
        action["pred"] = self.pred(info, m, m.node["kind"]["body"], "action_invariant", sc)
        action["frame"] = self.frame(info, action)

    def frame(self, info: SpecInfo, action: dict) -> list[str]:
        """The variables an action may change (checker.md §3)."""
        written: set[str] = set()
        primed: set[str] = set()

        def visit(n: dict) -> None:
            if n.get("k") == "assign" and "var" in n:
                written.add(n["var"])
            if n.get("k") == "prime":
                walk(n["arg"], lambda x: primed.add(x["name"]) if x.get("k") == "var" else None)

        walk(action["body"], visit)
        if action["pred"] is not None:
            walk(action["pred"]["expr"], visit)
        ghost = {n for n, (_, role) in info.fields.items() if role == "ghost"}
        if action["body"] is None:
            return [n for n, (_, role) in info.fields.items() if n in primed and role != "constant"]
        return [n for n, (_, role) in info.fields.items() if n in written or (n in ghost and n in primed)]

    def read_routine(self, m: Decl) -> None:
        """A function a predicate or body calls: an operator of a specification, or a function."""
        kind = m.node["kind"]
        owner = self.spec_of(m)
        info = self.specs.get(owner.qual) if owner is not None else None
        if info is not None:
            if m.short in info.operators:
                return
            params = kind["params"]
            sc = self.state_scope(info, m)
            plist = []
            for p in params[1:]:
                ty = self.ty(p["ty"], m.ns)
                sc.params[p["name"]] = ty
                plist.append({"name": p["name"], "type": ir_type(ty, self.enums), "wheres": self.wheres(info, m, ty, p["span"])})
            ret = self.ty(kind["ret"], m.ns) if kind["ret"] is not None else UNIT
            sc.returns = ret
            body = self.located(self.guard(info.diags, m, lambda: self.lower.body(kind["body"], sc)), m.file)
            if body is not None:
                info.operators[m.short] = {
                    "name": m.short,
                    "params": plist,
                    "returns": ir_type(ret, self.enums),
                    "body": body,
                    "at": self.at(m.file, m.node["span"]),
                }
            return
        if m.qual in self.functions:
            return
        sink = self.fdiags.setdefault(m.qual, [])
        sc = Scope(ns=m.ns)
        plist = []
        for p in kind["params"]:
            ty = self.ty(p["ty"], m.ns)
            sc.params[p["name"]] = ty
            plist.append({"name": p["name"], "type": ir_type(ty, self.enums), "wheres": self.wheres(None, m, ty, p["span"])})
        ret = self.ty(kind["ret"], m.ns) if kind["ret"] is not None else UNIT
        sc.returns = ret
        requires, ensures = [], []
        for c in m.node["contracts"]:
            if c["promise"]:
                ensures.append(self.ensures(None, m, c["cond"], sc))
            else:
                requires.append(self.fpred(m, c["cond"], sc))
        body = self.located(self.guard(sink, m, lambda: self.lower.body(kind["body"], sc)), m.file)
        if body is not None:
            self.functions[m.qual] = {
                "name": m.short,
                "qualname": m.qual,
                "params": plist,
                "returns": ir_type(ret, self.enums),
                "return_wheres": self.wheres(None, m, ret, m.node["span"]),
                "requires": [r for r in requires if r],
                "ensures": [e for e in ensures if e],
                "body": body,
                "at": self.at(m.file, m.node["span"]),
            }

    def fpred(self, m: Decl, e: dict, sc: Scope) -> dict | None:
        def go() -> dict:
            expr, ty = self.lower.expr(e, sc, BOOL)
            if ty.kind != "bool":
                raise Refuse("bad-clause", e["span"], f"a requires is a bool, not {ty.kind}")
            return {"expr": expr, "at": self.at(m.file, e["span"])}

        return self.guard(self.fdiags.setdefault(m.qual, []), m, go)

    # ------------------------------------------------------------------ models

    def value(self, e: dict, want: Ty | None = None) -> object:
        """A value written in a model or a default: an integer, bool, string or list of them."""
        match e["k"]:
            case "Lit":
                text = e["spelling"]
                if text in ("true", "false"):
                    return text == "true"
                if text.startswith('"'):
                    return text[1:-1]
                return int_literal(text)[0]
            case "Unary" if e["op"] == "Neg":
                inner = self.value(e["operand"])
                if isinstance(inner, int) and not isinstance(inner, bool):
                    return -inner
            case "List":
                return (
                    {"seq": [self.value(i) for i in e["items"]]}
                    if want is not None and want.kind == "vec"
                    else [self.value(i) for i in e["items"]]
                )
            case "Path" if e["name"] in ("true", "false"):
                return e["name"] == "true"
            case "Block" if not e["stmts"] and e["tail"] is not None:
                return self.value(e["tail"], want)
            case "DotCall" if dotted(e["recv"]) == "tt" and e["member"] == "range" and len(e["args"]) == 2:
                lo, hi = (self.value(a["value"]) for a in e["args"])
                if isinstance(lo, int) and isinstance(hi, int):
                    return list(range(lo, hi))
        raise Refuse("bad-domain", e["span"], "a value here is a literal: an integer, a bool, a string or a list of them")

    def chain(self, e: dict, opts: list[tuple[str, dict, list[dict]]]) -> tuple[str, dict]:
        """`tt.model<S>().m(..).n(..)` or `tt.contract("f").m(..)`: what is modelled, and each call in order."""
        if e["k"] == "Block" and not e["stmts"] and e["tail"] is not None:
            return self.chain(e["tail"], opts)
        if e["k"] == "DotCall" and dotted(e["recv"]) == "tt" and e["member"] == "model" and len(e["type_args"]) == 1:
            return "spec", e["type_args"][0]
        if e["k"] == "DotCall" and dotted(e["recv"]) == "tt" and e["member"] == "contract" and len(e["args"]) == 1:
            return "contract", e["args"][0]["value"]
        if e["k"] == "DotCall":
            modelled = self.chain(e["recv"], opts)
            opts.append((e["member"], e, [a["value"] for a in e["args"]]))
            return modelled
        raise Refuse(
            "bad-model", e["span"], 'a model is tt.model<Spec>() or tt.contract("function"), and the calls that configure it'
        )

    def read_models(self) -> list[dict]:
        out = []
        for m in self.decls:
            if m.kind == "Fn" and m.has("model"):
                model = self.model(m)
                if model is not None:
                    out.append(model)
        return out

    def model(self, m: Decl) -> dict | None:
        own: list[int] = []

        def err(code: str, span: list[int], message: str, severity: str = "error") -> None:
            own.append(self.report(code, m.file, span, message, severity))

        base = {
            "name": m.short,
            "at": self.at(m.file, m.node["span"]),
            "spec": None,
            "contract": None,
            "constants": [],
            "domains": [],
            "actions": [],
            "invariants": [],
            "properties": [],
            "symmetry": [],
            "state_constraint": None,
            "action_constraint": None,
            "check_deadlock": True,
        }
        opts: list[tuple[str, dict, list[dict]]] = []
        try:
            what, node = self.chain(m.node["kind"]["body"], opts)
            if what == "contract":
                return self.contract_model(m, node, opts, base, own, err)
            target = self.resolve(node["name"], m.ns) if node["k"] == "Path" else None
            if target is None or target.qual not in self.specs:
                raise Refuse("bad-model", node["span"], f"{node.get('name', 'this')} is no specification read here")
        except Refuse as r:
            err(r.code, r.span, r.message)
            return {**base, "diagnostics": own}
        info = self.specs[target.qual]
        base["spec"] = target.qual
        given: dict[str, tuple[dict, list[dict]]] = {}
        constants: dict[str, object] = {}
        domains: dict[str, object] = {}
        for name, call, args in opts:
            try:
                self.option(name, call, args, info, given, constants, domains)
            except Refuse as r:
                err(r.code, r.span, r.message)
        names = {
            "actions": [a["name"] for a in info.actions],
            "invariants": [c["name"] for c in info.clauses if c["kind"] in ("invariant", "action_invariant")],
            "properties": [c["name"] for c in info.clauses if c["kind"] == "property"],
        }
        for key, all_names in names.items():
            chosen = all_names
            if key in given:
                call, args = given[key]
                chosen = [n for a in args for n in self.names(a)]
                for n in chosen:
                    if n not in all_names:
                        err("unknown-name", call["span"], f"{info.decl.short} has no {key[:-1]} {n}")
            base[key] = chosen
        if not base["actions"] and not info.diags:
            err("no-actions", m.node["span"], f"{info.decl.short} has no action to check")
        if "check_deadlock" in given:
            base["check_deadlock"] = bool(self.value(given["check_deadlock"][1][0]))
        for key in ("state_constraint", "action_constraint"):
            if key in given:
                try:
                    base[key] = self.constraint(info, m, key, given[key][1][0])
                except Refuse as r:
                    err(r.code, r.span, r.message)
        for f in info.decl.node["kind"]["fields"]:
            ty, role = info.fields.get(f["name"], (None, ""))
            if role != "constant":
                continue
            if f["name"] in constants:
                base["constants"].append([f["name"], constants[f["name"]]])
            elif f["default"] is not None:
                base["constants"].append([f["name"], self.value(f["default"], ty)])
            else:
                err(
                    "unbound-constant",
                    m.node["span"],
                    f'the constant {f["name"]} has no value: give it with .constant("{f["name"]}", ...)',
                )
        for n in constants:
            if info.fields.get(n, (None, ""))[1] != "constant":
                err("unknown-name", m.node["span"], f"{info.decl.short} has no constant {n}")
        used: set[str] = set()
        for a in info.actions:
            if a["name"] not in base["actions"]:
                continue
            for p in a["params"]:
                key = f"{info.decl.short}.{a['name']}.{p['name']}"
                if p["type"]["t"] in ("bool", "variants"):
                    continue
                if key not in domains:
                    err("missing-domain", m.node["span"], f'{key} has no domain: give it with .domain("{key}", [...])')
                    continue
                used.add(key)
                values = domains[key]
                if not values:
                    err("vacuous", m.node["span"], f"the domain of {key} is empty")
                base["domains"].append([key, values])
        for key in domains:
            if key not in used:
                err("unused-domain", m.node["span"], f"{key} is the domain of no parameter the model checks", "warning")
        self.initial(info, m, err)
        return {**base, "diagnostics": [*dict.fromkeys([*info.diags, *own])]}

    def contract_model(self, m: Decl, node: dict, opts: list, base: dict, own: list[int], err) -> dict:  # noqa: ANN001
        name = self.value(node)
        f = self.resolve(name, m.ns) if isinstance(name, str) else None
        if f is None or f.kind != "Fn" or not f.node["contracts"] or self.spec_of(f) is not None:
            raise Refuse("bad-model", node["span"], f"{name} is no function with requires or ensures")
        self.read_routine(f)
        base["contract"] = f.qual
        domains: dict[str, object] = {}
        for opt, call, args in opts:
            if opt != "domain":
                raise Refuse("bad-model", call["span"], f"a contract's model takes domains only, not {opt}")
            self.option(opt, call, args, None, {}, {}, domains)
        used: set[str] = set()
        for p in f.node["kind"]["params"]:
            ty = self.ty(p["ty"], f.ns)
            key = f"{f.short}.{p['name']}"
            if ty.kind in ("bool", "enum", "option"):
                continue
            if key not in domains:
                err("missing-domain", m.node["span"], f'{key} has no domain: give it with .domain("{key}", [...])')
                continue
            used.add(key)
            if not domains[key]:
                err("vacuous", m.node["span"], f"the domain of {key} is empty")
            base["domains"].append([key, domains[key]])
        for key in domains:
            if key not in used:
                err("unused-domain", m.node["span"], f"{key} is the domain of no parameter the model checks", "warning")
        return {**base, "diagnostics": [*dict.fromkeys([*self.fdiags.get(f.qual, []), *own])]}

    def constraint(self, info: SpecInfo, m: Decl, key: str, e: dict) -> dict | None:
        """`.state_constraint("f")`: the predicate `f` of the state, as a model's constraint."""
        name = self.value(e)
        f = self.resolve(name, m.ns) if isinstance(name, str) else None
        if f is None or f.kind != "Fn" or self.spec_of(f) is not info.decl or len(f.node["kind"]["params"]) != 1:
            raise Refuse("bad-model", e["span"], f"{name} is no function of {info.decl.short}'s state alone")
        return self.pred(
            info,
            f,
            f.node["kind"]["body"],
            "invariant" if key == "state_constraint" else "action_invariant",
            self.state_scope(info, f),
        )

    def names(self, e: dict) -> list[str]:
        if e["k"] != "List" or any(i["k"] != "Lit" or not i["spelling"].startswith('"') for i in e["items"]):
            raise Refuse("bad-model", e["span"], "names are a list of strings")
        return [i["spelling"][1:-1] for i in e["items"]]

    def option(
        self, name: str, call: dict, args: list[dict], info: SpecInfo | None, given: dict, constants: dict, domains: dict
    ) -> None:
        arity = {
            "constant": 2,
            "domain": 2,
            "actions": 1,
            "invariants": 1,
            "properties": 1,
            "check_deadlock": 1,
            "state_constraint": 1,
            "action_constraint": 1,
        }
        if name not in arity:
            raise Refuse("bad-model", call["span"], f"a model has no {name}")
        if len(args) != arity[name]:
            raise Refuse("bad-arity", call["span"], f"{name} takes {arity[name]} arguments, not {len(args)}")
        if name in ("constant", "domain"):
            key = self.value(args[0])
            if not isinstance(key, str):
                raise Refuse("bad-model", args[0]["span"], f"the first argument of {name} is a name")
            table = constants if name == "constant" else domains
            if key in table:
                raise Refuse("duplicate-clause", call["span"], f"{key} is given twice")
            value = self.value(args[1])
            if name == "domain" and not isinstance(value, list):
                raise Refuse("bad-domain", args[1]["span"], "a domain is a list of values")
            table[key] = value
        else:
            given[name] = (call, args)

    def initial(self, info: SpecInfo, m: Decl, err) -> None:  # noqa: ANN001
        """A state variable nothing says the initial value of."""
        said = {c["name"] for c in info.clauses if c["kind"] == "init"}
        del said
        if not any(c["kind"] == "init" for c in info.clauses) and not any(
            f["default"] is not None for f in info.decl.node["kind"]["fields"]
        ):
            err("no-init", m.node["span"], f"{info.decl.short} has no init clause")

    # ------------------------------------------------------------------ the document

    def spec_ir(self, info: SpecInfo) -> dict:
        d = info.decl
        constants, variables = [], []
        for f in d.node["kind"]["fields"]:
            if f["name"] not in info.fields:
                continue
            (constants if info.fields[f["name"]][1] == "constant" else variables).append(self.field_ir(info, f))
        init = [c["pred"] for c in info.clauses if c["kind"] == "init"]
        mentioned: set[str] = set()
        for p in init:
            walk(p["expr"], lambda n: mentioned.add(n["name"]) if n.get("k") == "var" else None)
        for v in variables:
            if "default" in v and v["name"] not in mentioned:
                init.append(
                    {
                        "expr": {
                            "k": "op",
                            "op": "eq",
                            "args": [{"k": "var", "name": v["name"], "primed": False}, lit(v["default"])],
                        },
                        "at": v["at"],
                    }
                )
        return {
            "name": d.short,
            "qualname": d.qual,
            "at": self.at(d.file, d.node["span"]),
            "constants": constants,
            "variables": variables,
            "init": [self.settle(p) for p in init],
            "clauses": [c for c in info.clauses if c["kind"] != "init"],
            "operators": list(info.operators.values()),
            "actions": info.actions,
            "refinements": [],
        }

    def settle(self, pred: dict) -> dict:
        """An init predicate as a checker reads it: `lo <= x && x <= hi` says `x in lo..hi`."""
        conjuncts: list[dict] = []

        def split(e: dict) -> None:
            if e["k"] == "op" and e["op"] == "and":
                split(e["args"][0])
                split(e["args"][1])
            else:
                conjuncts.append(e)

        split(pred["expr"])
        bounds: dict[str, dict[str, int]] = {}
        rest = []
        for c in conjuncts:
            a = c["args"] if c["k"] == "op" else []
            if (
                c["k"] == "op"
                and c["op"] in ("int.ge", "int.le", "int.gt", "int.lt")
                and len(a) == 2
                and a[0].get("k") == "var"
                and a[1].get("k") == "lit"
                and isinstance(a[1]["v"], int)
            ):
                bounds.setdefault(a[0]["name"], {})[c["op"]] = a[1]["v"]
            else:
                rest.append(c)
        out = []
        for name, b in bounds.items():
            lo = b.get("int.ge", b["int.gt"] + 1 if "int.gt" in b else None)
            hi = b["int.le"] + 1 if "int.le" in b else b.get("int.lt")
            if lo is None or hi is None:
                rest += [
                    {"k": "op", "op": o, "args": [{"k": "var", "name": name, "primed": False}, lit(v)]} for o, v in b.items()
                ]
                continue
            var = {"k": "var", "name": name, "primed": False}
            out.append(
                {"k": "op", "op": "set.contains", "args": [{"k": "op", "op": "set.range", "args": [lit(lo), lit(hi)]}, var]}
            )
        parts = [*out, *rest]
        expr = parts[0]
        for p in parts[1:]:
            expr = {"k": "op", "op": "and", "args": [expr, p]}
        return {**pred, "expr": expr}

    def document(self) -> dict:
        self.read_all()
        models = self.read_models()
        while self.wanted:  # a function a model's actions call
            self.read_routine(self.wanted.pop())
        return {
            "temporal_ir": 0,
            "language": "blood",
            "files": self.files,
            "specs": [self.spec_ir(i) for i in self.specs.values()],
            "functions": list(self.functions.values()),
            "models": models,
            "diagnostics": self.diags,
        }


def load(paths: list[str]) -> dict:
    """The IR document of the Blood files `paths`."""
    return Program(parse(paths)).document()
