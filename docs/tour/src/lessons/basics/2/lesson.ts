import { action, init, invariant, Model, range, requires, spec, type State } from "temporal-typing";

@spec({
  init: init((s: Thermostat) => range(18, 23).includes(s.current)),
  comfortable: invariant((s: Thermostat) => 18 <= s.current && s.current <= 22),
})
export class Thermostat {
  current!: State<number>;
  target: State<number> = 20;

  @requires((s: Thermostat) => s.current < s.target)
  @action()
  warm(): void {
    this.current += 1;
  }

  @requires((s: Thermostat) => s.current > s.target)
  @action()
  cool(): void {
    this.current -= 1;
  }
}

export const thermostatModel = new Model(Thermostat, { checkDeadlock: false });
