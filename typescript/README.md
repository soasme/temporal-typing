# Temporal Typing for TypeScript

Behavioural specifications for TypeScript, written as decorators and types,
with the semantics of TLA⁺ ([docs/semantics.md](https://github.com/soasme/temporal-typing/blob/main/docs/semantics.md)). The
front-end reads them from source, never running it, and writes each model as
a [Temporal IR](https://github.com/soasme/temporal-typing/blob/main/docs/ir.md) document that a checker, such as Tanny, checks.

Its exports, commands and the IR it writes are stable from 1.0 ([ROADMAP.md](https://github.com/soasme/temporal-typing/blob/main/ROADMAP.md)). It reads your code with the `typescript` you installed, 5.9.3 to 6.

```ts
import { action, init, invariant, Model, prime, range, spec, type State } from "temporal-typing";

@spec({
  init: init((s: HourClock) => range(1, 13).includes(s.hr)),
  typeOk: invariant((s: HourClock) => 1 <= s.hr && s.hr <= 12),
})
export class HourClock {
  hr!: State<number>;

  @action((s: HourClock) => prime(s.hr) === (s.hr !== 12 ? s.hr + 1 : 1))
  tick(): void {
    this.hr = this.hr !== 12 ? this.hr + 1 : 1;
  }
}

export const hourClockModel = new Model(HourClock);
```

A specified class type-checks and runs as it did: decorators run no
predicate, and `State<T>` is `T`. From a checkout, build the front-end and read a file:

```
$ cd typescript && npm ci && npm run build
$ node dist/src/cli.js examples/hour_clock.ts
examples/hour_clock.ts:23: hourClockModel: HourClock; 1 action; invariants typeOk
1 file: 1 specification, 0 contracts, 1 model; 0 errors, 0 warnings
$ node dist/src/cli.js --ir examples/hour_clock.ts > hour_clock.json
$ tanny check hour_clock.json
PASS examples/hour_clock.ts::hourClockModel  12 states
```

A counterexample Tanny finds, `npx temporal-typing replay report.json`
replays on the code itself, where `report.json` is `tanny check --json`'s
output: each step, then the failure.

The declarations, and the meaning each construct has, are in
[docs/languages/typescript.md](https://github.com/soasme/temporal-typing/blob/main/docs/languages/typescript.md);
[docs/guide.md](https://github.com/soasme/temporal-typing/blob/main/docs/guide.md)
is a tour, in TypeScript and in Python.

The examples in [examples](https://github.com/soasme/temporal-typing/tree/main/typescript/examples) are the Python examples, ported, with
the same verdicts.
