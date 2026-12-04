import { action, init, invariant, Model, prime, requires, spec, type State, unchanged } from "temporal-typing";

@spec({
  init: init((s: WaterTank) => s.level === 0 && s.valveOpen === false),
  withinCapacity: invariant((s: WaterTank) => 0 <= s.level && s.level <= 5),
})
export abstract class WaterTank {
  level!: State<number>;
  valveOpen!: State<boolean>;

  @requires((s: WaterTank) => !s.valveOpen)
  @action((s: WaterTank) => prime(s.valveOpen) === true && unchanged(s.level))
  openValve!: () => void;

  @requires((s: WaterTank) => s.valveOpen)
  @action((s: WaterTank) => prime(s.valveOpen) === false)
  closeValve!: () => void;

  @requires((s: WaterTank) => s.valveOpen && s.level < 5)
  @action((s: WaterTank) => prime(s.level) === s.level + 1)
  fill!: () => void;

  @requires((s: WaterTank) => s.level > 0)
  @action((s: WaterTank) => prime(s.level) === s.level - 1)
  drain!: () => void;
}

export const tankModel = new Model(WaterTank);
