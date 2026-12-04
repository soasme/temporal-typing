import { action, invariant, Model, spec, type State } from "temporal-typing";

@spec({
  valid: invariant((s: Lamp) => s.on === true || s.on === false),
})
export class Lamp {
  on: State<boolean> = false;

  @action()
  toggle(): void {
    this.on = !this.on;
  }
}

export const lampModel = new Model(Lamp);
