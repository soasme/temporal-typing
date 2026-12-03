"""Differential fuzzing of the Rust front-end against rustc.

Each run writes random specifications as one Rust program. Compiled by rustc
in a debug build, the program explores each specification's states itself,
calling the methods as Rust runs them, a panic a runtime failure. The
front-end reads the same file, and a checker checks the IR: its verdict must
be one the program found, and a PASS must count the states it counted.

    python3 rust/fuzz/diff.py --tanny PATH [--runs 20] [--seed 1] [--specs 40] [--mir] [--playback] [--work DIR]

With --mir, the front-end reads the bodies as rustc's MIR of them, which
Charon (CHARON, else charon) writes. With --playback, each failure tanny
finds is played back on the code as a test, which must pass: the
counterexample's every state is one Rust reaches. --work keeps each run's
crate and IR.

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
FRONTEND = Path(os.environ.get("CARGO_TARGET_DIR", RUST / "target")) / "debug" / "temporal-typing"

INTS = {
    "i8": (-128, 127),
    "u8": (0, 255),
    "i16": (-32768, 32767),
    "u16": (0, 65535),
    "i32": (-2147483648, 2147483647),
}


STATE = re.compile(r"\bs\.")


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
        if "xs" in self.vars:
            options += [
                lambda: f"({me}.xs.len() as {t})",
                lambda: f"({me}.xs.iter().fold(0u8, |a, b| a.wrapping_add(*b)) as {t})",
                lambda: f"({me}.xs.last().copied().unwrap_or(1u8) as {t})",
                lambda: f"({me}.xs.iter().filter(|x| **x > 1).count() as {t})",
                lambda: f"({me}.xs.iter().map(|x| *x as {t}).max().unwrap_or({self.lit(t)}))",
            ]
        if "o" in self.vars:
            options += [
                lambda: f"({me}.o.unwrap_or(0i8) as {t})",
                lambda: f"({me}.o.map(|z| z.wrapping_mul(2)).unwrap_or(1i8) as {t})",
            ]
        if "st" in self.vars:
            options += [
                lambda: f"({me}.st.len() as {t})",
                lambda: f"({me}.st.iter().copied().max().unwrap_or(0u8) as {t})",
                lambda: f"({me}.st.iter().map(|x| *x as {t}).sum::<{t}>())",
            ]
        if "mode" in self.vars:
            options.append(lambda: f"(match {me}.mode {{ Mode::A => {self.lit(t)}, Mode::B(k) => (k as {t}) }})")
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
            special = []
            if "xs" in self.vars:
                special += [lambda: f"{me}.xs.contains(&{self.expr('u8', me, 2)})", lambda: f"{me}.xs.is_empty()"]
                special.append(lambda: f"{me}.xs.iter().all(|x| *x < 3)")
            if "o" in self.vars:
                special += [lambda: f"{me}.o.is_some()", lambda: f"{me}.o.is_some_and(|z| z < 0)"]
            if "st" in self.vars:
                special += [lambda: f"{me}.st.contains(&{self.expr('u8', me, 2)})"]
            if "mode" in self.vars:
                special += [lambda: f"matches!({me}.mode, Mode::B(_))", lambda: f"({me}.mode == Mode::A)"]
            if special and self.rng.random() < 0.3:
                return self.rng.choice(special)()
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
        u8e = lambda: self.expr("u8", "self")  # noqa: E731
        if "xs" in self.vars:
            forms += [
                lambda: f"self.xs.push({u8e()});",
                lambda: f"if let Some(z) = self.xs.pop() {{ self.{v} = z as {t}; }}",
                lambda: f"let t: u8 = {u8e()}; self.xs[{self.rng.randint(0, 1)}] = t;",
                lambda: "self.xs.sort();",
                lambda: "self.xs.reverse();",
                lambda: f"self.xs.retain(|x| *x != {self.rng.randint(0, 5)}u8);",
                lambda: "self.xs.truncate(1);",
                lambda: f"for x in self.xs.clone() {{ self.{v} = self.{v}.wrapping_add(x as {t}); }}",
            ]
        if "o" in self.vars:
            forms += [
                lambda: f"self.o = Some({self.expr('i8', 'self')});",
                lambda: "self.o = None;",
                lambda: "if let Some(z) = self.o { self.o = z.checked_add(1); }",
                lambda: "self.o = self.o.map(|z| z / 2);",
                lambda: (
                    f"match self.o {{ Some(z) if z > 0 => {{ self.{v} = z as {t}; }} Some(0) => {{ self.o = None; }} Some(_) => {{ {self.stmt(2)} }} None => {{ self.o = Some(1); }} }}"
                ),
            ]
        if "st" in self.vars:
            forms += [lambda: f"self.st.insert({u8e()});", lambda: f"self.st.remove(&{u8e()});"]
        if "mode" in self.vars:
            forms += [
                lambda: f"self.mode = Mode::B({u8e()});",
                lambda: "self.mode = Mode::A;",
                lambda: (
                    f"match self.mode {{ Mode::A => {{ self.mode = Mode::B(1); }} Mode::B(0) => {{ self.mode = Mode::A; }} Mode::B(k) => {{ self.{v} = k as {t}; }} }}"
                ),
            ]
        return self.rng.choice(forms)()

    def write(self) -> str:
        rng = self.rng
        name = f"S{self.i}"
        for k in range(rng.randint(1, 3)):
            self.vars[f"v{k}"] = rng.choice(list(INTS))
        if rng.random() < 0.4:
            self.vars["flag"] = "bool"
        for v, t in [("xs", "Vec<u8>"), ("o", "Option<i8>"), ("st", "BTreeSet<u8>"), ("mode", "Mode")]:
            if rng.random() < 0.3:
                self.vars[v] = t
        types = sorted({t for t in self.vars.values() if t in INTS})
        for t in types:
            a, b = self.lo_hi(t)
            self.domains[t] = sorted(rng.sample(range(a, b + 1), rng.randint(1, 3)))
        # each variable's initial value, as a predicate and as Rust
        empty = {"xs": ("s.xs.is_empty()", "Vec::new()"), "o": ("s.o.is_none()", "None")}
        empty |= {"st": ("s.st.is_empty()", "BTreeSet::new()"), "mode": ("s.mode == Mode::A", "Mode::A")}
        init_pred, init = {}, {}
        for v, t in self.vars.items():
            if v in empty:
                init_pred[v], init[v] = empty[v]
            else:
                x = str(rng.choice([False, True])).lower() if t == "bool" else str(rng.randint(*self.lo_hi(t)))
                init_pred[v], init[v] = f"s.{v} == {x}", x
        bounds = [f"({a}..={b}).contains(&s.{v})" for v, t in self.vars.items() if t in INTS for a, b in [self.lo_hi(t)]]
        small = {
            "xs": "s.xs.len() <= 2",
            "o": "s.o.is_none_or(|z| (-3..=3).contains(&z))",
            "st": "s.st.len() <= 2",
            "mode": "!matches!(s.mode, Mode::B(k) if k > 4)",
        }
        bounds += [small[v] for v in self.vars if v in small]
        bound = " && ".join(bounds)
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

        # public: a played-back test, at the file's root, builds the state
        fields = ", ".join(f"#[state] pub {v}: {t}" for v, t in self.vars.items())
        clauses = [f"start = init(|s| {' && '.join(init_pred.values())})"]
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
        # the invariants again, of `x`: `s.xs` is `x.xs`
        invs = "".join(f'if !({STATE.sub("x.", c)}) {{ return Some("invariant {n}"); }} ' for n, c in invariants)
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

#[derive(Clone, Copy, PartialEq, Eq, Hash, Debug)]
pub enum Mode { A, B(u8) }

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


def run(
    tanny: str,
    seed: int,
    n: int,
    work: Path,
    beyond: list[str],
    tally: Counter[str],
    mir: bool = False,
    replay: bool = False,
) -> list[str]:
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
    if mir:
        frontend = subprocess.run([str(FRONTEND), "--ir", "--mir", "src/main.rs"], cwd=crate, capture_output=True, text=True)
        if frontend.returncode == 2:
            return [f"seed {seed}: Charon refuses the program: {frontend.stderr[-3000:]}"]
    else:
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
    if replay:
        problems += played_back(seed, crate, src, work, checked.stdout, tally)
    return problems


def played_back(seed: int, crate: Path, src: str, work: Path, verdicts: str, tally: Counter[str]) -> list[str]:
    """Each failure tanny found, played back on the code as a test: one that
    fails is a counterexample the code does not have."""
    (work / "verdicts.json").write_text(verdicts)
    pb = subprocess.run(
        [str(FRONTEND), "--playback", str(work / "verdicts.json"), "src/main.rs"], cwd=crate, capture_output=True, text=True
    )
    if pb.returncode != 0:
        return [f"seed {seed}: playback fails: {pb.stderr[-2000:]}"]
    tally["not replayed"] += pb.stderr.count("not replayed")
    main = crate / "src" / "main.rs"
    main.write_text(src + pb.stdout)
    tested = subprocess.run(["cargo", "test", "-q"], cwd=crate, capture_output=True, text=True, timeout=1800)
    main.write_text(src)
    passed = re.search(r"test result: \w+\. (\d+) passed", tested.stdout)
    if passed is None:
        return [f"seed {seed}: the played-back tests do not run: {tested.stderr[-3000:]}"]
    tally["replayed"] += int(passed.group(1))
    problems = []
    failed = r"---- temporal_typing_playback::(model\d+)_fails_\S+ stdout ----\n(.*?)(?=\n---- |\nfailures:)"
    for m in re.finditer(failed, tested.stdout, re.S):
        i = int(m.group(1).removeprefix("model"))
        problems.append(
            f"seed {seed} {m.group(1)}: tanny's counterexample does not replay on the code: {m.group(2).strip()[-500:]}\n{spec_text(src, i)}"
        )
    return problems


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--tanny", required=True)
    ap.add_argument("--runs", type=int, default=20)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--specs", type=int, default=40)
    ap.add_argument("--mir", action="store_true", help="read the bodies as rustc's MIR, which Charon writes")
    ap.add_argument("--work", help="the directory to write each run's crate and IR in, kept after")
    ap.add_argument("--playback", action="store_true", help="replay each failure on the code, as a test")
    args = ap.parse_args()
    if args.mir or args.playback:
        subprocess.run(["cargo", "build", "-q", "-p", "temporal-typing-frontend"], cwd=RUST, check=True)
    problems: list[str] = []
    beyond: list[str] = []
    tally: Counter[str] = Counter()
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(args.work) if args.work else Path(tmp)
        for r in range(args.runs):
            found = run(args.tanny, args.seed + r, args.specs, work, beyond, tally, args.mir, args.playback)
            for p in found:
                print(p, "\n", flush=True)
            problems += found
    print(f"{args.runs} runs of {args.specs} specifications: {len(problems)} disagreements; {len(beyond)} past 32 bits")
    print("verdicts: " + ", ".join(f"{k} {n}" for k, n in tally.most_common()))
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
