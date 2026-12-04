import {
  action,
  type Constant,
  equal,
  fairness,
  forall,
  init,
  invariant,
  leadsTo,
  Model,
  type ModelValue,
  modelValue,
  prime,
  property,
  requires,
  spec,
  type State,
  symmetry,
  weakFairness,
} from "temporal-typing";

type Node = ModelValue<"Node">;

@spec({
  init: init((s: Cluster) => equal(s.ready, new Set())),
  subset: invariant((s: Cluster) => s.ready.isSubsetOf(s.nodes)),
  fair: fairness((s: Cluster) => forall(s.nodes, (n) => weakFairness(s.join(n)))),
  allJoin: property((s: Cluster) => leadsTo(s.ready.size === 0, equal(s.ready, s.nodes))),
})
export abstract class Cluster {
  nodes!: Constant<ReadonlySet<Node>>;
  ready!: State<ReadonlySet<Node>>;

  @requires((s: Cluster, n: Node) => !s.ready.has(n))
  @action((s: Cluster, n: Node) => equal(prime(s.ready), s.ready.union(new Set([n]))))
  join!: (n: Node) => void;
}

const n1 = modelValue<Node>("n1");
const n2 = modelValue<Node>("n2");
const n3 = modelValue<Node>("n3");
const NODES = new Set([n1, n2, n3]);

export const fullModel = new Model(Cluster, { constants: { nodes: NODES }, domains: { Node: NODES }, checkDeadlock: false });
export const safetyModel = new Model(Cluster, {
  constants: { nodes: symmetry(n1, n2, n3) },
  domains: { Node: NODES },
  properties: [],
  checkDeadlock: false,
});
