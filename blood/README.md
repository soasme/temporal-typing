# Temporal Typing for Blood

Behavioural specifications for [Blood](https://blood-lang.org), written as
ordinary Blood with the semantics of TLA⁺ ([docs/semantics.md](../docs/semantics.md)).
The front-end reads them with the compiler's own parser, never running them, and
writes each model as a [Temporal IR](../docs/ir.md) document that a checker, such
as Tanny, checks.

This front-end is experimental: it is in the repository to try, and is not
released. Its declarations, command and IR may change. Blood is pre-alpha, and
the front-end reads the compiler 0.0.30.

```blood
/// tt.spec
pub struct HourClock { pub hr: u8 }

/// tt.init
pub fn start(s: HourClock) -> bool { s.hr >= 1 && s.hr <= 12 }

/// tt.invariant
pub fn type_ok(s: HourClock) -> bool { s.hr >= 1 && s.hr <= 12 }

/// tt.action
pub fn tick(mut s: HourClock) {
    s.hr = if s.hr != 12 { s.hr + 1 } else { 1 }
}

/// tt.model
pub fn hour_clock_model() -> tt.Model<HourClock> { tt.model<HourClock>() }
```

The declarations and the meaning of each construct are in
[docs/languages/blood.md](../docs/languages/blood.md).

## Layout

- `lib/`: the package `tt`, the calls a specification makes. Nothing in it runs.
- `examples/`: the examples, with the verdict a checker owes each model, and
  `blood test` tests that run the code as it was.
- `cases/`: `pass`, `fail` and `refused` cases, each with its goldens.
- `dump/`: `ttdump`, which prints the compiler's parse of files as JSON. It is
  built against the compiler's source at the release the front-end reads.
- `temporal_typing_blood/`: the front-end, in Python with no dependencies.

## Building and running

The compiler, 0.0.30, is installed from [blood-lang.org](https://blood-lang.org).
From the repository root:

```
$ make blood BLOOD=$HOME/.blood/toolchains/v0.0.30/blood
$ PYTHONPATH=blood python3 -m temporal_typing_blood blood/examples/hour_clock.blood
$ PYTHONPATH=blood python3 -m temporal_typing_blood --ir blood/examples/hour_clock.blood > hour_clock.json
```

`make blood` fetches the compiler's source at the tag into `build/blood`, adds
`dump/` to its workspace and builds `build/blood/ttdump`; `TTDUMP` names another.
`cd blood && blood check && blood test` is the compiler's own check of the
examples and the cases. `python -m unittest tests.test_blood` needs `ttdump`, and
tanny and `blood` on the path for the verdicts and the compiler's checks.
