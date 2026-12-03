"""Differential fuzzing of the TypeScript front-end against JavaScript.

Each run writes random specifications as one TypeScript program. Compiled by
tsc and run by node, the program explores each specification's states
itself, calling the methods as JavaScript runs them: an exception is a
runtime failure, except `throw new Error("refused")`, a step not taken. The
front-end reads the same file, and a checker checks the IR: its verdict must
be one the program found, and a PASS must count the states it counted.

    python3 typescript/fuzz/diff.py --tanny PATH [--runs 20] [--seed 1] [--specs 40]

Needs node and the package built (npm run build). Prints each disagreement
with its spec, and exits 1 if any.
"""

from __future__ import annotations

import argparse
import json
import random
import re
import shutil
import subprocess
import sys
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

PACKAGE = Path(__file__).resolve().parent.parent
STATE = re.compile(r"\bs\.")
LO, HI = -3, 3  # the values a state's numbers are bounded to
ELEMS = 9  # and its elements


@dataclass
class Spec:
    i: int
    rng: random.Random
    vars: dict[str, str] = field(default_factory=dict)  # name -> "number", "boolean", or the collection's
    param: bool = False
    locals: int = 0

    def lit(self) -> str:
        v = self.rng.randint(LO, HI)
        return f"({v})" if v < 0 else str(v)

    def divisor(self) -> str:
        return self.rng.choice(["2", "3", "(-2)", "1", "(-1)"])

    def leaf(self, me: str) -> str:
        options: list[Callable[[], str]] = [self.lit]
        options += [lambda v=v: f"{me}.{v}" for v, t in self.vars.items() if t == "number"] * 2
        if self.param:
            options += [lambda: "p"] * 2
        if "xs" in self.vars:
            options += [
                lambda: f"{me}.xs.length",
                lambda: f"({me}.xs.at({self.rng.randint(-2, 2)}) ?? {self.lit()})",
                lambda: f"{me}.xs.reduce((a, b) => a + b, 0)",
                lambda: f"{me}.xs.filter((x) => x > 1).length",
            ]
        if "st" in self.vars:
            options.append(lambda: f"{me}.st.size")
        if "m" in self.vars:
            options += [lambda: f"{me}.m.size", lambda: f"({me}.m.get({self.lit()}) ?? {self.lit()})"]
        if "o" in self.vars:
            options.append(lambda: f"({me}.o ?? {self.lit()})")
        return self.rng.choice(options)()

    def expr(self, me: str, depth: int = 0) -> str:
        if depth >= 2 or self.rng.random() < 0.35:
            return self.leaf(me)

        def x() -> str:
            return self.expr(me, depth + 1)

        forms: list[Callable[[], str]] = [
            lambda: f"({x()} + {x()})",
            lambda: f"({x()} - {x()})",
            lambda: f"({x()} * {x()})",
            lambda: f"Math.floor({x()} / {self.divisor()})",
            lambda: f"Math.trunc({x()} / {self.divisor()})",
            lambda: f"({x()} % {self.divisor()})",
            lambda: f"Math.min({x()}, {x()})",
            lambda: f"Math.max({x()}, {x()})",
            lambda: f"Math.abs({x()})",
            lambda: f"(-{x()})",
            lambda: f"({self.cond(me, depth + 1)} ? {x()} : {x()})",
        ]
        return self.rng.choice(forms)()

    def varied(self, me: str, e: str) -> str:
        """`e`, or a variable where `e` reads none: tsc refuses to compare two
        literal types that differ, or to test one that is always truthy."""
        if re.search(rf"\b{me}\.|\bp\b", e):
            return e
        return f"{me}.{self.rng.choice([v for v, t in self.vars.items() if t == 'number'])}"

    def cond(self, me: str, depth: int = 0) -> str:
        if depth >= 2 or self.rng.random() < 0.5:
            special: list[Callable[[], str]] = []
            if "flag" in self.vars:
                special.append(lambda: f"{me}.flag")
            if "xs" in self.vars:
                special += [
                    lambda: f"{me}.xs.includes({self.expr(me, 2)})",
                    lambda: f"{me}.xs.some((x) => x < 0)",
                    lambda: f"{me}.xs.every((x) => x !== 2)",
                ]
            if "st" in self.vars:
                special.append(lambda: f"{me}.st.has({self.expr(me, 2)})")
            if "m" in self.vars:
                special.append(lambda: f"{me}.m.has({self.expr(me, 2)})")
            if "o" in self.vars:
                special += [lambda: f"({me}.o === undefined)", lambda: f"({me}.o !== undefined && {me}.o > 0)"]
            special.append(lambda: f"({self.varied(me, self.expr(me, depth + 1))} ? true : false)")
            if special and self.rng.random() < 0.35:
                return self.rng.choice(special)()
            op = self.rng.choice(["<", "<=", "===", "!==", ">", ">="])
            left = self.varied(me, self.expr(me, depth + 1))
            return f"({left} {op} {self.expr(me, depth + 1)})"

        def c() -> str:
            return self.cond(me, depth + 1)

        joins: list[Callable[[], str]] = [lambda: f"!{c()}", lambda: f"({c()} && {c()})", lambda: f"({c()} || {c()})"]
        return self.rng.choice(joins)()

    def local(self, v: str, value: str) -> str:
        self.locals += 1
        return f"const t{self.locals} = {value}; this.{v} = t{self.locals};"

    def stmt(self, depth: int = 0) -> str:
        nums = [v for v, t in self.vars.items() if t == "number"]
        v = self.rng.choice(nums)

        def e() -> str:
            return self.expr("this")

        forms: list[Callable[[], str]] = [
            lambda: f"this.{v} = {e()};",
            lambda: f"this.{v} = {e()};",
            lambda: f"this.{v} {self.rng.choice(['+=', '-=', '*='])} {e()};",
            lambda: self.local(v, e()),
        ]
        if depth < 2:
            forms.append(lambda: f"if ({self.cond('this')}) {{ {self.stmt(depth + 1)} }} else {{ {self.stmt(depth + 1)} }}")
        if "flag" in self.vars:
            forms.append(lambda: f"this.flag = {self.cond('this')};")
        if "xs" in self.vars:
            forms += [
                lambda: f"this.xs.push({e()});",
                lambda: "this.xs.pop();",
                lambda: f"this.xs = this.xs.with({self.rng.randint(-2, 2)}, {e()});",
                lambda: "this.xs.sort((a, b) => a - b);",
                lambda: "this.xs.reverse();",
                lambda: f"this.xs = this.xs.filter((x) => x !== {self.lit()});",
                lambda: "this.xs = this.xs.slice(0, 1);",
                lambda: f"for (const x of this.xs) {{ this.{v} += x; }}",
            ]
        if "st" in self.vars:
            # a set's and a map's elements are kept small as they go in: bounding
            # them after would spread the set, which the front-end refuses
            forms += [lambda: f"this.st.add({e()} % 5);", lambda: f"this.st.delete({e()});"]
        if "m" in self.vars:
            forms += [lambda: f"this.m.set({e()} % 5, {e()} % 5);", lambda: f"this.m.delete({e()});"]
        if "o" in self.vars:
            forms += [
                lambda: f"this.o = {e()};",
                lambda: "this.o = undefined;",
                lambda: "if (this.o !== undefined) { this.o = this.o + 1; }",
            ]
        return self.rng.choice(forms)()

    def write(self) -> tuple[str, str]:
        """The specification, and the reference that explores it."""
        rng = self.rng
        name = f"C{self.i}"
        for k in range(rng.randint(1, 3)):
            self.vars[f"v{k}"] = "number"
        if rng.random() < 0.4:
            self.vars["flag"] = "boolean"
        kinds = {"xs": "number[]", "st": "Set<number>", "m": "Map<number, number>", "o": "number | undefined"}
        for v, t in kinds.items():
            if rng.random() < 0.3:
                self.vars[v] = t
        empty = {"xs": "[]", "st": "new Set()", "m": "new Map()", "o": "undefined"}
        init = {}
        for v, t in self.vars.items():
            if v in empty:
                init[v] = empty[v]
            elif t == "boolean":
                init[v] = rng.choice(["false", "true"])
            else:
                init[v] = str(rng.randint(LO, HI))
        is_init = {
            "xs": "s.xs.length === 0",
            "st": "s.st.size === 0",
            "m": "s.m.size === 0",
            "o": "s.o === undefined",
        }
        init_pred = " && ".join(is_init.get(v, f"s.{v} === {x}") for v, x in init.items())
        bounds = [f"s.{v} >= {LO} && s.{v} <= {HI}" for v, t in self.vars.items() if t == "number"]
        small = f"(x) => x >= -{ELEMS} && x <= {ELEMS}"
        bound_of = {
            "xs": f"s.xs.length <= 2 && s.xs.every({small})",
            "st": "s.st.size <= 2",
            "m": "s.m.size <= 2",
            "o": f"(s.o === undefined || (s.o >= {LO} && s.o <= {HI}))",
        }
        bounds += [bound_of[v] for v in self.vars if v in bound_of]
        bound = " && ".join(bounds)
        invariants = []
        if rng.random() < 0.5:
            invariants = [(f"inv{k}", self.cond("s")) for k in range(rng.randint(1, 2))]
        domain = sorted(rng.sample(range(LO, HI + 1), rng.randint(1, 3)))
        actions = []
        for k in range(rng.randint(1, 3)):
            self.param = rng.random() < 0.5
            body = " ".join(self.stmt() for _ in range(rng.randint(1, 3)))
            if rng.random() < 0.15:
                body = f'if ({self.cond("this")}) {{ throw new Error("refused"); }} ' + body
            actions.append((f"act{k}", self.param, body))
        self.param = False

        fields = "\n".join(f"  {v}: State<{t}> = {init[v]};" for v, t in self.vars.items())
        clauses = [f"  start: init((s: {name}) => {init_pred}),"]
        clauses += [f"  {n}: invariant((s: {name}) => {c})," for n, c in invariants]
        methods = []
        for a, param, body in actions:
            sig = "p: number" if param else ""
            req = f"(s: {name}{', p: number' if param else ''}) => {bound}"
            methods.append(f"  @action()\n  @requires({req})\n  {a}({sig}): void {{ {body} }}")
        domains = f"domains: {{ number: [{', '.join(map(str, domain))}] }}, " if any(p for _, p, _ in actions) else ""
        steps = []
        for a, param, _ in actions:
            if param:
                steps.append(f'for (const p of [{", ".join(map(str, domain))}]) step(out, s, "{a}", (t) => t.{a}(p));')
            else:
                steps.append(f'step(out, s, "{a}", (t) => t.{a}());')
        invs = " ".join(f'if (!({STATE.sub("x.", c)})) return "invariant {n}";' for n, c in invariants)
        copy = "; ".join(
            f"t.{v} = " + {"xs": "[...s.xs]", "st": "new Set(s.st)", "m": "new Map(s.m)"}.get(v, f"s.{v}") for v in self.vars
        )
        bound_x = STATE.sub("x.", bound)
        reference = f"""
function reference{self.i}(): Outcome {{
  const copy = (s: c.{name}): c.{name} => {{ const t = new c.{name}(); {copy}; return t; }};
  const bound = (x: c.{name}): boolean => {bound_x};
  const invariant = (x: c.{name}): string | undefined => {{ {invs} return undefined; }};
  return explore(new c.{name}(), copy, (s, out) => {{ if (bound(s)) {{ {" ".join(steps)} }} }}, invariant);
}}
"""
        return (
            f"""
@spec({{
{chr(10).join(clauses)}
}})
export class {name} {{
{fields}

{chr(10).join(methods)}
}}

export const model{self.i} = new Model({name}, {{ {domains}checkDeadlock: false }});
""",
            reference,
        )


HEADER = """import { action, init, invariant, Model, requires, spec, type State } from "temporal-typing";
"""

PRELUDE = """import * as c from "./case.js";

type Outcome = { states: number; fails: string[] };

/** A state's value: sets and maps in order, so that equal states are one key. */
function key(s: object): string {
  return JSON.stringify(Object.entries(s), (_, v: unknown) => {
    if (v === undefined) return "undefined";
    if (v instanceof Set) return { set: [...(v as Set<number>)].sort((a, b) => a - b) };
    if (v instanceof Map) return { map: [...(v as Map<number, number>)].sort((a, b) => a[0] - b[0]) };
    return v;
  });
}

/** A step of `act` from `s`: its successor, none where it refused, or the runtime failure it is. */
function step<S>(out: { copy: (s: S) => S; next: (S | string)[] }, s: S, act: string, f: (t: S) => void): void {
  const t = out.copy(s);
  try {
    f(t);
    out.next.push(t);
  } catch (e) {
    if (e instanceof Error && e.message === "refused") return;
    out.next.push(`runtime ${act}`);
  }
}

/** Breadth first, as a checker: every state reached, and the failures. */
function explore<S extends object>(init: S, copy: (s: S) => S, next: (s: S, out: { copy: (s: S) => S; next: (S | string)[] }) => void, invariant: (s: S) => string | undefined): Outcome {
  const check = (s: S): string | undefined => {
    try {
      return invariant(s);
    } catch {
      return "runtime predicate";
    }
  };
  const seen = new Set([key(init)]);
  const fails = new Set<string>();
  let level: S[] = [];
  const f = check(init);
  if (f) fails.add(f);
  else level.push(init);
  while (level.length > 0 && seen.size < 200000) {
    const later: S[] = [];
    for (const s of level) {
      const out = { copy, next: [] as (S | string)[] };
      next(s, out);
      for (const r of out.next) {
        if (typeof r === "string") {
          fails.add(r);
          continue;
        }
        const k = key(r);
        if (seen.has(k)) continue;
        seen.add(k);
        const g = check(r);
        if (g) fails.add(g);
        else later.push(r);
      }
    }
    level = later;
  }
  return { states: seen.size, fails: [...fails].sort() };
}
"""


def program(specs: list[Spec]) -> tuple[str, str]:
    """The specifications, read by the front-end, and the program that explores them."""
    written = [s.write() for s in specs]
    calls = "\n".join(f'console.log(JSON.stringify({{ model: "model{s.i}", ...reference{s.i}() }}));' for s in specs)
    return HEADER + "".join(w[0] for w in written), PRELUDE + "".join(w[1] for w in written) + "\n" + calls + "\n"


def spec_text(src: str, i: int) -> str:
    m = re.search(rf"@spec\(\{{\n  start: init\(\(s: C{i}\).*?export const model{i} = [^\n]*", src, re.S)
    return m.group(0) if m else ""


def run(tanny: str, seed: int, n: int, beyond: list[str], tally: Counter[str]) -> list[str]:
    rng = random.Random(seed)
    specs = [Spec(i, random.Random(rng.random())) for i in range(n)]
    src, ref = program(specs)
    work = PACKAGE / ".fuzz"
    shutil.rmtree(work, ignore_errors=True)
    work.mkdir()
    (work / "tsconfig.json").write_text(
        json.dumps(
            {
                "extends": "../tsconfig.json",
                "compilerOptions": {"rootDir": ".", "outDir": "out", "declaration": False},
                "include": ["case.ts", "reference.ts"],
            }
        )
    )
    case = work / "case.ts"
    case.write_text(src)
    (work / "reference.ts").write_text(ref)
    tsc = subprocess.run(
        ["node", str(PACKAGE / "node_modules/typescript/bin/tsc"), "-p", str(work)], capture_output=True, text=True
    )
    if tsc.returncode != 0:
        # the generator does not follow tsc's narrowing: `v !== 2 || v !== 0`
        # compares the literal 2 with 0, and a dead branch writes a never;
        # tsc refuses both, and such a run is skipped
        narrowed = (" TS2367:", " TS2872:", "to type 'never'")
        if all(any(n in line for n in narrowed) for line in tsc.stdout.splitlines() if "error TS" in line):
            beyond.append(f"seed {seed}: tsc refuses what its narrowing makes of the program")
            return []
        return [f"seed {seed}: tsc refuses the program:\n{tsc.stdout[:3000]}"]
    ran = subprocess.run(["node", str(work / "out" / "reference.js")], capture_output=True, text=True, timeout=600)
    reference = {o["model"]: o for o in map(json.loads, ran.stdout.splitlines())}
    if ran.returncode != 0:
        i = len(reference)
        return [f"seed {seed}: the program stops at model{i}: {ran.stderr[-800:]}\n{spec_text(src, i)}"]
    frontend = subprocess.run(["node", str(PACKAGE / "dist/src/cli.js"), "--ir", str(case)], capture_output=True, text=True)
    doc = json.loads(frontend.stdout)
    problems = []
    for d in doc["diagnostics"]:
        if d["severity"] == "error":
            line = src.splitlines()[d["at"][1] - 1].strip()
            problems.append(f"seed {seed}: the front-end refuses: [{d['code']}] {d['message']}\n    {line[:300]}")
    ir = work / "case.json"
    ir.write_text(frontend.stdout)
    checked = subprocess.run([tanny, "check", "--json", str(ir)], capture_output=True, text=True, timeout=1800)
    report = json.loads(checked.stdout)
    for v in report["verdicts"]:
        model = v["model"]
        ref = reference[model]
        i = int(model.removeprefix("model"))
        said = f"{v['verdict']} {v['kind'] or ''} {v['name'] or ''}".strip()
        tally[f"{v['verdict']} {v['kind'] or ''}".strip()] += 1
        if v["verdict"] == "PASS":
            states = int(v["detail"].split(" states")[0])
            if ref["fails"] or states != ref["states"]:
                problems.append(f"seed {seed} {model}: tanny {said} {states} states; node {ref}\n{spec_text(src, i)}")
        elif v["verdict"] == "FAIL":
            got = f"{v['kind']} {v['name'] or 'predicate'}"
            if got not in ref["fails"]:
                problems.append(f"seed {seed} {model}: tanny {said} ({v['detail']}); node {ref}\n{spec_text(src, i)}")
        elif "an integer past what TLA⁺ holds" in v["detail"]:
            beyond.append(f"seed {seed} {model}")
        else:
            problems.append(f"seed {seed} {model}: tanny {said}: {v['detail'][:300]}; node {ref}\n{spec_text(src, i)}")
    shutil.rmtree(work, ignore_errors=True)
    return problems


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--tanny", required=True)
    ap.add_argument("--runs", type=int, default=20)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--specs", type=int, default=40)
    args = ap.parse_args()
    problems: list[str] = []
    beyond: list[str] = []
    tally: Counter[str] = Counter()
    for r in range(args.runs):
        found = run(args.tanny, args.seed + r, args.specs, beyond, tally)
        for p in found:
            print(p, "\n", flush=True)
        problems += found
    print(f"{args.runs} runs of {args.specs} specifications: {len(problems)} disagreements; {len(beyond)} skipped")
    for b in beyond:
        if "tsc" in b:
            print(b)
    print("verdicts: " + ", ".join(f"{k} {n}" for k, n in tally.most_common()))
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
