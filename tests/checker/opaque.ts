/**
 * An opaque function: its body is not read, and its trusted contract stands for each call from an action's body.
 *
 * Expected:
 *     trusted: PASS
 *     precondition: FAIL precondition parse
 *     tooLoose: FAIL invariant bounded
 *     domainLacks: FAIL contract parse
 *     noResultDomain: ERROR missing-domain
 *     ofOpaque: ERROR bad-model
 */

import { action, contract, invariant, Model, range, spec, type State } from "temporal-typing";

export const parse = contract(
  { requires: [(text: string) => text !== ""], ensures: [(result: number, _text: string) => 0 <= result && result <= 2], opaque: true },
  function parse(text: string): number {
    // outside what a checker reads: no checker reads it
    try {
      return Number(JSON.parse(text).n);
    } catch {
      return 0;
    }
  },
);

export const loose = contract({ ensures: [(result: number, _text: string) => result >= 0], opaque: true }, function loose(text: string): number {
  return text.length;
});

@spec({ bounded: invariant((s: Reader) => 0 <= s.n && s.n <= 2) })
export class Reader {
  n: State<number> = 0;
  source: State<string> = "{}";

  @action()
  load(): void {
    this.n = parse(this.source);
  }

  @action()
  forget(): void {
    this.source = "";
  }
}

@spec({ bounded: invariant((s: Loose) => 0 <= s.n && s.n <= 2) })
export class Loose {
  n: State<number> = 0;

  @action()
  load(): void {
    this.n = loose("abc");
  }
}

// n is 0, 1 or 2: parse's contract says so
export const trusted = new Model(Reader, { domains: { number: range(0, 4) }, actions: ["load"] });
// after forget, parse("") breaks its precondition
export const precondition = new Model(Reader, { domains: { number: range(0, 4) } });
// loose may give 3
export const tooLoose = new Model(Loose, { domains: { number: range(0, 4) } });
// no value of 3..5 is in 0..2
export const domainLacks = new Model(Reader, { domains: { number: range(3, 6) }, actions: ["load"] });
export const noResultDomain = new Model(Reader, { actions: ["load"] });
export const ofOpaque = new Model(parse, { domains: { string: ["{}"] } });
