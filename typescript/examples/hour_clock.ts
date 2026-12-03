/**
 * The hour clock of Lamport's Specifying Systems: a clock that shows only the hour.
 *
 * Expected:
 *     hourClockModel: PASS
 */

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
