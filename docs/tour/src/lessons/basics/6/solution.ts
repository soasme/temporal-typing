import { action, actionInvariant, implies, Model, prime, spec, type State } from "temporal-typing";

type Color = "red" | "green" | "yellow";

@spec({
  noRedToYellow: actionInvariant((s: TrafficLight) => implies(s.color === "red", prime(s.color) !== "yellow")),
  noGreenToRed: actionInvariant((s: TrafficLight) => implies(s.color === "green", prime(s.color) !== "red")),
})
export class TrafficLight {
  color: State<Color> = "red";

  @action()
  advance(): void {
    if (this.color === "red") {
      this.color = "green";
    } else if (this.color === "green") {
      this.color = "yellow";
    } else {
      this.color = "red";
    }
  }
}

export const lightModel = new Model(TrafficLight);
