"""Differential fuzzing of the Rust front-end against rustc.

Each run writes random specifications as one Rust program. Compiled by rustc
in a debug build, the program explores each specification's states itself,
calling the methods as Rust runs them, a panic a runtime failure. The
front-end reads the same file, and a checker checks the IR: its verdict must
be one the program found, and a PASS must count the states it counted.

    python3 rust/fuzz/diff.py --tanny PATH [--runs 20] [--seed 1] [--specs 40]

Needs cargo. Prints each disagreement with its spec, and exits 1 if any.
"""

from __future__ import annotations

import argparse
import json
import os
import random
import re
import subprocess
import sys
import tempfile
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

RUST = Path(__file__).resolve().parent.parent

INTS = {
    "i8": (-128, 127),
    "u8": (0, 255),
    "i16": (-32768, 32767),
    "u16": (0, 65535),
    "i32": (-2147483648, 2147483647),
}


def signed(t: str) -> bool:
    return t.startswith("i")


@dataclass
class Spec:
    i: int
    rng: random.Random
    vars: dict[str, str] = field(default_factory=dict)  # name -> type
    params: dict[str, str] = field(default_factory=dict)  # of the action being written
    domains: dict[str, list[int]] = field(default_factory=dict)

    def lo_hi(self, t: str) -> tuple[int, int]:
        return (-3, 3) if signed(t) else (0, 5)

    def lit(self, t: str) -> str:
        r = self.rng.random()
        lo, hi = INTS[t]
        if r < 0.06:
            return f"{t}::MAX"
        if r < 0.1 and signed(t):
            return f"{t}::MIN"
        a, b = self.lo_hi(t)
        v = self.rng.randint(a, b)
        return f"({v}{t})" if v < 0 else f"{v}{t}"

    def leaf(self, t: str, me: str) -> str:
        options = [lambda: self.lit(t)]
        same = [v for v, vt in self.vars.items() if vt == t]
        options += [lambda v=v: f"{me}.{v}" for v in same] * 2
        options += [lambda p=p: p for p, pt in self.params.items() if pt == t] * 2
        other = [v for v, vt in self.vars.items() if vt != t and vt in INTS]
        options += [lambda v=v: f"({me}.{v} as {t})" for v in other]
        return self.rng.choice(options)()

    def expr(self, t: str, me: str, depth: int = 0) -> str:
        if depth >= 2 or self.rng.random() < 0.35:
            return self.leaf(t, me)
        x = lambda: self.expr(t, me, depth + 1)  # noqa: E731
        forms = [
            lambda: f"({x()} + {x()})",
            lambda: f"({x()} - {x()})",
            lambda: f"({x()} * {x()})",
            lambda: f"({x()} / {x()})",
            lambda: f"({x()} % {x()})",
            lambda: f"{x()}.wrapping_add({x()})",
            lambda: f"{x()}.wrapping_sub({x()})",
            lambda: f"{x()}.wrapping_mul({x()})",
            lambda: f"{x()}.saturating_add({x()})",
            lambda: f"{x()}.saturating_sub({x()})",
            lambda: f"{x()}.max({x()})",
            lambda: f"{x()}.min({x()})",
            lambda: f"{x()}.rem_euclid({x()})",
            lambda: f"{x()}.pow({self.rng.randint(0, 3)})",
            lambda: f"{x()}.checked_add({x()}).unwrap_or({self.lit(t)})",
            lambda: f"{x()}.checked_sub({x()}).unwrap_or({self.lit(t)})",
            lambda: f"(if {self.cond(me, depth + 1)} {{ {x()} }} else {{ {x()} }})",
        ]
        if signed(t):
            forms.append(lambda: f"{x()}.abs()")
            forms.append(lambda: f"(-{x()})")
        return self.rng.choice(forms)()

    def cond(self, me: str, depth: int = 0) -> str:
        bools = [v for v, vt in self.vars.items() if vt == "bool"]
        if depth >= 2 or self.rng.random() < 0.5:
            if bools and self.rng.random() < 0.3:
                return f"{me}.{self.rng.choice(bools)}"
            t = self.rng.choice([vt for vt in self.vars.values() if vt in INTS])
            op = self.rng.choice(["<", "<=", "==", "!=", ">", ">="])
            return f"({self.expr(t, me, depth + 1)} {op} {self.expr(t, me, depth + 1)})"
        c = lambda: self.cond(me, depth + 1)  # noqa: E731
        return self.rng.choice([lambda: f"!{c()}", lambda: f"({c()} && {c()})", lambda: f"({c()} || {c()})"])()

    def stmt(self, depth: int = 0) -> str:
        ints = [v for v, vt in self.vars.items() if vt in INTS]
        bools = [v for v, vt in self.vars.items() if vt == "bool"]
        v = self.rng.choice(ints)
        t = self.vars[v]
        forms = [
            lambda: f"self.{v} = {self.expr(t, 'self')};",
            lambda: f"self.{v} = {self.expr(t, 'self')};",
            lambda: f"self.{v} {self.rng.choice(['+=', '-=', '*='])} {self.expr(t, 'self')};",
            lambda: f"if let Some(z) = self.{v}.checked_sub({self.expr(t, 'self')}) {{ self.{v} = z; }}",
            lambda: f"let t: {t} = {self.expr(t, 'self')}; self.{v} = t;",
        ]
        if depth < 2:
            forms.append(lambda: f"if {self.cond('self')} {{ {self.stmt(depth + 1)} }} else {{ {self.stmt(depth + 1)} }}")
        if bools:
            b = self.rng.choice(bools)
            forms.append(lambda: f"self.{b} = {self.cond('self')};")
        if self.rng.random() < 0.15:
            forms.append(lambda: f"assert!({self.cond('self')});")
        return self.rng.choice(forms)()

    def write(self) -> str:
        rng = self.rng
        name = f"S{self.i}"
        for k in range(rng.randint(1, 3)):
            self.vars[f"v{k}"] = rng.choice(list(INTS))
        if rng.random() < 0.4:
            self.vars["flag"] = "bool"
        types = sorted({t for t in self.vars.values() if t in INTS})
        for t in types:
            a, b = self.lo_hi(t)
            self.domains[t] = sorted(rng.sample(range(a, b + 1), rng.randint(1, 3)))
        init = {
            v: (str(rng.choice([False, True])).lower() if t == "bool" else str(rng.randint(*self.lo_hi(t))))
            for v, t in self.vars.items()
        }
        bound = " && ".join(
            f"({a}..={b}).contains(&s.{v})" for v, t in self.vars.items() if t in INTS for a, b in [self.lo_hi(t)]
        )
        invariants = []
        if rng.random() < 0.5:
            invariants = [(f"inv{k}", self.cond("s")) for k in range(rng.randint(1, 2))]
        actions = []
        for k in range(rng.randint(1, 3)):
            self.params = {}
            if rng.random() < 0.5:
                self.params["p"] = rng.choice(types)
            body = " ".join(self.stmt() for _ in range(rng.randint(1, 3)))
            actions.append((f"act{k}", dict(self.params), body))
        self.params = {}

        def lit(t: str, v: int) -> str:
            return f"({v}{t})" if v < 0 else f"{v}{t}"

        fields = ", ".join(f"#[state] {v}: {t}" for v, t in self.vars.items())
        clauses = [f"start = init(|s| {' && '.join(f's.{v} == {x}' for v, x in init.items())})"]
        clauses += [f"{n} = invariant(|s| {c})" for n, c in invariants]
        methods = []
        for a, ps, body in actions:
            sig = "".join(f", {p}: {t}" for p, t in ps.items())
            methods.append(f"    #[action]\n    #[requires(|s| {bound})]\n    pub fn {a}(&mut self{sig}) {{ {body} }}")
        domains = "".join(
            f".domain::<{t}>([{', '.join(lit(t, v) for v in d)}])"
            for t, d in self.domains.items()
            if any(t in p.values() for _, p, _ in actions)
        )
        steps = []
        for a, ps, _ in actions:
            if ps:
                t = ps["p"]
                values = ", ".join(lit(t, v) for v in self.domains[t])
                steps.append(f'for p in [{values}] {{ step(out, s, "{a}", |t| t.{a}(p)); }}')
            else:
                steps.append(f'step(out, s, "{a}", |t| t.{a}());')
        invs = "".join(f'if !({c.replace("s.", "x.")}) {{ return Some("invariant {n}"); }} ' for n, c in invariants)
        return f"""
#[allow(unused_parens, unused_variables, unused_mut, arithmetic_overflow, unconditional_panic, clippy::all)]
pub mod m{self.i} {{
use temporal_typing::*;
use super::*;

#[derive(Spec, Clone, PartialEq, Eq, Hash, Debug)]
pub struct {name} {{ {fields} }}

#[spec({", ".join(clauses)})]
impl {name} {{
{chr(10).join(methods)}
}}

pub fn model{self.i}() -> Model<{name}> {{
    Model::new(){domains}.check_deadlock(false)
}}

pub fn reference() -> Outcome {{
    let init = {name} {{ {", ".join(f"{v}: {x}" for v, x in init.items())} }};
    let bound = |s: &{name}| {bound or "true"};
    let invariant = |x: &{name}| -> Option<&'static str> {{ {invs}None }};
    explore(init, |s, out| {{ if bound(s) {{ {" ".join(steps)} }} }}, invariant)
}}
}}
"""


PRELUDE = """
use std::collections::{HashSet, BTreeSet};
use std::hash::Hash;
use std::panic::{catch_unwind, AssertUnwindSafe};

pub struct Outcome { pub states: usize, pub fails: BTreeSet<String>, pub first: BTreeSet<String> }

/// A step of `act` from `s`: its successor, or the runtime failure it is.
pub fn step<S: Clone>(out: &mut Vec<Result<S, String>>, s: &S, act: &str, f: impl FnOnce(&mut S)) {
    let mut t = s.clone();
    match catch_unwind(AssertUnwindSafe(move || { f(&mut t); t })) {
        Ok(t) => out.push(Ok(t)),
        Err(_) => out.push(Err(format!("runtime {act}"))),
    }
}

/// Breadth first, as a checker: every state reached, and the failures, the
/// first level's apart.
pub fn explore<S: Clone + Eq + Hash>(init: S, next: impl Fn(&S, &mut Vec<Result<S, String>>), invariant: impl Fn(&S) -> Option<&'static str>) -> Outcome {
    // an invariant that panics is a failure of the state too
    let invariant = |s: &S| catch_unwind(AssertUnwindSafe(|| invariant(s))).unwrap_or(Some("runtime predicate"));
    let mut seen = HashSet::new();
    let mut fails = BTreeSet::new();
    let mut first = BTreeSet::new();
    seen.insert(init.clone());
    let mut level = vec![];
    match invariant(&init) {
        Some(f) => { fails.insert(f.to_string()); }
        None => level.push(init),
    }
    if !fails.is_empty() { first = fails.clone(); }
    while !level.is_empty() && seen.len() < 200_000 {
        let mut later = vec![];
        let mut here = BTreeSet::new();
        for s in &level {
            let mut out = vec![];
            next(s, &mut out);
            for r in out {
                match r {
                    Err(f) => { here.insert(f); }
                    Ok(t) => {
                        if seen.insert(t.clone()) {
                            match invariant(&t) {
                                Some(f) => { here.insert(f.to_string()); }
                                None => later.push(t),
                            }
                        }
                    }
                }
            }
        }
        if first.is_empty() { first = here.clone(); }
        fails.extend(here);
        level = later;
    }
    Outcome { states: seen.len(), fails, first }
}
"""


def program(specs: list[Spec]) -> str:
    bodies = "".join(s.write() for s in specs)
    calls = "\n".join(f'    {{ let o = m{s.i}::reference(); println!("{{}}", serde_like("model{s.i}", &o)); }}' for s in specs)
    return f"""{PRELUDE}
fn serde_like(model: &str, o: &Outcome) -> String {{
    let q = |xs: &BTreeSet<String>| xs.iter().map(|x| format!("\\"{{x}}\\"")).collect::<Vec<_>>().join(",");
    format!("{{{{\\"model\\":\\"{{model}}\\",\\"states\\":{{}},\\"fails\\":[{{}}],\\"first\\":[{{}}]}}}}", o.states, q(&o.fails), q(&o.first))
}}
{bodies}
fn main() {{
    std::panic::set_hook(Box::new(|_| {{}}));
{calls}
}}
"""


def spec_text(src: str, i: int) -> str:
    m = re.search(rf"pub mod m{i} \{{.*?\npub fn model{i}\(\)", src, re.S)
    return m.group(0) if m else ""


# Manyan's integers have 32 bits: a model that computes past them is beyond it
BEYOND = "an integer past what TLA⁺ holds"


def run(tanny: str, seed: int, n: int, work: Path, beyond: list[str], tally: Counter[str]) -> list[str]:
    rng = random.Random(seed)
    specs = [Spec(i, random.Random(rng.random())) for i in range(n)]
    src = program(specs)
    crate = work / "case"
    (crate / "src").mkdir(parents=True, exist_ok=True)
    (crate / "Cargo.toml").write_text(
        f'[package]\nname = "case"\nedition = "2024"\n\n[dependencies]\ntemporal-typing = {{ path = "{RUST / "temporal-typing"}" }}\n\n[workspace]\n'
    )
    main = crate / "src" / "main.rs"
    main.write_text(src)
    build = subprocess.run(["cargo", "build", "-q"], cwd=crate, capture_output=True, text=True)
    if build.returncode != 0:
        errors = [line for line in build.stderr.splitlines() if line.startswith("error")]
        return [f"seed {seed}: rustc refuses the program: {errors[:3]}\n{build.stderr[:3000]}"]
    target = Path(os.environ.get("CARGO_TARGET_DIR", crate / "target"))
    ran = subprocess.run([str(target / "debug" / "case")], capture_output=True, text=True, timeout=600)
    reference = {o["model"]: o for o in map(json.loads, ran.stdout.splitlines())}
    if ran.returncode != 0:
        i = len(reference)
        return [f"seed {seed}: the program stops at model{i} ({ran.returncode}): {ran.stderr[-500:]}\n{spec_text(src, i)}"]
    frontend = subprocess.run(
        ["cargo", "run", "-q", "-p", "temporal-typing-frontend", "--", "--ir", str(main)],
        cwd=RUST,
        capture_output=True,
        text=True,
    )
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
                problems.append(f"seed {seed} {model}: tanny {said} {states} states; rustc {ref}\n{spec_text(src, i)}")
        elif v["verdict"] == "FAIL":
            # a failed assert! is a panic, as any other runtime failure
            kind = "runtime" if v["kind"] == "assertion" else v["kind"]
            got = f"{kind} {v['name'] or 'predicate'}"
            if got not in ref["fails"]:
                problems.append(f"seed {seed} {model}: tanny {said} ({v['detail']}); rustc {ref}\n{spec_text(src, i)}")
        elif BEYOND in v["detail"]:
            beyond.append(f"seed {seed} {model}")
        else:
            problems.append(f"seed {seed} {model}: tanny {said}: {v['detail'][:300]}; rustc {ref}\n{spec_text(src, i)}")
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
    with tempfile.TemporaryDirectory() as tmp:
        for r in range(args.runs):
            found = run(args.tanny, args.seed + r, args.specs, Path(tmp), beyond, tally)
            for p in found:
                print(p, "\n", flush=True)
            problems += found
    print(f"{args.runs} runs of {args.specs} specifications: {len(problems)} disagreements; {len(beyond)} past 32 bits")
    print("verdicts: " + ", ".join(f"{k} {n}" for k, n in tally.most_common()))
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
