import { action, invariant, Model, range, requires, spec, type State, type Where } from "temporal-typing";

type Status = "idle" | "running";
const oneToThree = (x: number) => 1 <= x && x <= 3;
type Priority = Where<number, typeof oneToThree>;

@spec({
  valid: invariant((s: Worker) => s.status === "idle" || s.priority !== undefined),
})
export class Worker {
  status: State<Status> = "idle";
  priority: State<Priority | undefined> = undefined;

  @requires((s: Worker, _p: Priority) => s.status === "idle")
  @action()
  start(p: Priority): void {
    this.status = "running";
    this.priority = p;
  }

  @requires((s: Worker) => s.status === "running")
  @action()
  finish(): void {
    this.status = "idle";
    this.priority = undefined;
  }
}

export const workerModel = new Model(Worker, { domains: { Priority: range(1, 4) } });
