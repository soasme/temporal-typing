---
title: Where to Go From Here
---

Congratulations — you've completed **A Tour of Temporal Typing**!

You now know how to specify state machines, invariants, conforming implementations, refined
types, ghost variables, function contracts, temporal properties, weak and strong fairness,
refinement mappings, and finite models.

### Try it on your own machine

```py
pip install temporal-typing
python -m temporal_typing path/to/your_spec.py
```

```ts
npm install temporal-typing
npx temporal-typing path/to/your_spec.ts
```

### Checkers &amp; further reading

- [Tanny](https://github.com/soasme/tanny){: target="_blank" rel="noopener" } — model checker for
  Temporal Typing annotations, built on
  [Manyan](https://github.com/soasme/manyan){: target="_blank" rel="noopener" }.
- [Guide (`docs/guide.md`)](../../guide.md) — concise written tour of every declaration.
- [Semantics (`docs/semantics.md`)](../../semantics.md) — exact TLA⁺ meaning of every construct.
- [Checker Specification (`docs/checker.md`)](../../checker.md) — what every conforming checker
  accepts, checks, and reports.
- [TypeScript (`docs/languages/typescript.md`)](../../languages/typescript.md) — every declaration
  in TypeScript, and the JavaScript meaning it is given.
  {: .ts }
- [Examples (`examples/`)](../../../examples/) — HourClock, DieHard, BankAccount, RingBuffer,
  Mutex, Semaphore, TwoPhaseCommit, and Contracts.

<div class="callout try" markdown="span">
**Sandbox:** The editor on the right is a free playground. Try editing `Playground` — add a
state variable, an invariant, or a second action — and click **Check**!
</div>
