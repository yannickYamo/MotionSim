// The links of an open block on the drawing: each In and Out chip of its door drawn as one
// connection from the lit block's part to the other block's, along the way the power or the
// signal really goes. On the board, along its nets (the bus from the input by the DC link to the
// stage, the gates from the controller, the stage's output to its terminal) and, where no net
// joins two parts, as a trace laid along the board's own axes; off the board, along the cable
// to the motor's terminal box as the harness is laid (scene.ts routeOf). Geometry alone: the
// model's points in, polylines out, so a test can hold every end to the part it names.

import { AXES } from "./build";
import type { V3 } from "./build";
import { routeOf } from "./scene";
import type { SceneModel } from "./scene";
import { blockGroups } from "./focus";
import type { BlockId } from "./focus";

/** How long a door's links and glow take to come and go: one move, kept here so the page's first
 *  load (which places the links' figures) never waits for the drawing's 3D code. */
export const LINK_MS = 240;

/** A chip of the open door: what it says, the other block, and which way it flows. */
export interface Chip {
  /** The open block, whose door the chip is in. */
  block: BlockId;
  other: BlockId;
  /** In: the other block gives to this one; out: this one gives to the other. */
  way: "in" | "out";
  said: string;
}

/** One run of a link, in the flow's direction; `head` where it ends at the block it feeds. */
interface Run {
  pts: V3[];
  head: boolean;
}

/** A chip drawn: its runs, the giver and the taker, and where its figure is set (the far end). */
export interface Link {
  key: string;
  from: BlockId;
  to: BlockId;
  runs: Run[];
  said: string;
  /** The other block's end: where the chip's figure is written. */
  far: V3;
  /** The open block's own end: where its callout's dot sits on its part. */
  near: V3;
}

/** The chip's key, the same on the drawing and on the door (data-block-go in its In or Out). */
export const chipKey = (c: Pick<Chip, "block" | "other" | "way">): string => `${c.block}:${c.way}:${c.other}`;

/** The board's places a link runs between, and the motor's cable ends. */
type Node = "input" | "link" | "stage" | "control" | "out" | "aux" | "front_end" | "M";

/** The nets' own edges: a link along one of them follows its copper, drawn straight. */
const NET_EDGES = new Set(["input-link", "link-stage", "control-stage", "stage-out"]);

/** The way between two blocks, giver first, as the board's places it passes. The control has no
 *  part of its own: from the controller it is the loop it closes, out to the motor (a unit's
 *  stage); from anything else, the controller it runs on. */
function wayOf(a: BlockId, b: BlockId, motor: boolean): Node[] | null {
  // Each way from its first block to its second; a link the other way runs it turned.
  const ways: [BlockId, BlockId, Node[]][] = [
    ["budget", "switch", ["input", "link", "stage"]],
    ["budget", "front_end", ["input", "front_end"]],
    ["front_end", "switch", ["front_end", "link", "stage"]],
    ["budget", "motor", ["input", "link", "stage", "out", "M"]],
    ["budget", "supply", ["input", "aux"]],
    ["switch", "motor", ["stage", "out", "M"]],
    ["switch", "supply", ["stage", "aux"]],
    ["switch", "control", ["stage", "control"]],
    ["switch", "controller", ["stage", "control"]],
    ["motor", "control", ["M", "out", "control"]],
    ["supply", "controller", ["aux", "control"]],
    ["controller", "control", motor ? ["control", "stage", "out", "M"] : ["control", "stage"]],
  ];
  const fwd = ways.find(([x, y]) => x === a && y === b);
  if (fwd) return fwd[2];
  const back = ways.find(([x, y]) => x === b && y === a);
  return back ? [...back[2]].reverse() : null;
}

/** The middle of a group's box, set down on the face its part stands on (along the board's normal). */
function seated(s: SceneModel, group: string, n: V3): V3 | null {
  const b = s.built.bounds.get(group);
  if (!b) return null;
  const mid: V3 = [0, 1, 2].map((k) => (b.min[k] + b.max[k]) / 2) as V3;
  const k = n.findIndex((x) => x !== 0);
  const foot = n[k] > 0 ? b.min[k] : b.max[k];
  mid[k] = foot + n[k] * 0.4;
  return mid;
}

/** Where each of the board's places is, in the product: the nets' own points where they are drawn,
 *  else the middle of the part, on the board. */
function places(s: SceneModel): Partial<Record<Exclude<Node, "M">, V3>> {
  const n = AXES[s.board.facing][2];
  const net = (kind: string) => s.nets.find((x) => x.kind === kind)?.points ?? [];
  const [power, gate, phase] = [net("power"), net("gate"), net("phase")];
  const own = (g: string) => (s.built.bounds.has(g) ? (seated(s, g, n) ?? undefined) : undefined);
  const stageGroup = ["inverter", "boost", "charger", "solar"].find((g) => s.built.bounds.has(g)) ?? "";
  const link = power[1] ?? own("link");
  return {
    // The bus enters at the board's input; where that is not drawn (a board read from its file),
    // at its DC link.
    input: s.built.bounds.has(s.boardGroups[1] ?? "") ? power[0] : link,
    link,
    stage: power[2] ?? gate[1] ?? own(stageGroup),
    control: gate[0] ?? own("control"),
    out: phase[1],
    aux: own("aux"),
    front_end: own("front_end"),
  };
}

/** A trace laid on the board between two of its places: along the board's x, up its normal where
 *  the two stand on different boards of a stack, then along its y. Never across the case. */
function trace(s: SceneModel, a: V3, b: V3): V3[] {
  const [u, , n] = AXES[s.board.facing];
  const d: V3 = [b[0] - a[0], b[1] - a[1], b[2] - a[2]];
  const along = (p: V3, ax: V3, k: number): V3 => [p[0] + ax[0] * k, p[1] + ax[1] * k, p[2] + ax[2] * k];
  const dot = (x: V3, y: V3) => x[0] * y[0] + x[1] * y[1] + x[2] * y[2];
  const p1 = along(a, u, dot(d, u));
  const p2 = along(p1, n, dot(d, n));
  return dedupe([a, p1, p2, b]);
}

const same = (a: V3, b: V3) => Math.hypot(a[0] - b[0], a[1] - b[1], a[2] - b[2]) < 1e-6;
const dedupe = (pts: V3[]): V3[] => pts.filter((p, i) => i === 0 || !same(p, pts[i - 1]));

/** The board's part of a way, place to place: the nets' edges straight, the rest as traces. */
function onBoard(s: SceneModel, nodes: Node[], at: Partial<Record<string, V3>>): V3[] | null {
  const pts: V3[] = [];
  for (let i = 0; i < nodes.length; i++) {
    const p = at[nodes[i]];
    if (!p) return null;
    if (i === 0) {
      pts.push(p);
      continue;
    }
    const edge = [nodes[i - 1], nodes[i]].sort().join("-");
    const q = pts[pts.length - 1];
    pts.push(...(NET_EDGES.has(edge) ? [p] : trace(s, q, p).slice(1)));
  }
  return dedupe(pts);
}

/** The motor's cables, each from the board's output terminal to a motor's terminal box. */
const motorCables = (s: SceneModel) => s.cables.filter((c) => c.door === "motor");

/** A chip's link on this drawing, or null where the product has no part for one of its blocks
 *  (a unit's motor). Its runs go from the giver to the taker. */
export function linkOf(s: SceneModel, chip: Chip): Link | null {
  const [from, to] = chip.way === "in" ? [chip.other, chip.block] : [chip.block, chip.other];
  const cables = motorCables(s);
  const ways = wayOf(from, to, cables.length > 0 && blockGroups(s, "motor").length > 0);
  if (!ways) return null;
  const at = places(s);
  const m = ways.indexOf("M");
  let runs: Run[];
  if (m < 0) {
    const pts = onBoard(s, ways, at);
    runs = pts && pts.length > 1 ? [{ pts, head: true }] : [];
  } else {
    if (!cables.length) return null;
    // The board's stretch, from the output terminal; each motor its cable from there.
    const board = onBoard(s, m === 0 ? ways.slice(1).reverse() : ways.slice(0, m), at);
    if (!board) return null;
    const leads = cables.map((c) => routeOf(c.a, c.z));
    runs = leads.map((lead, i) => {
      const whole = dedupe(i === 0 ? [...board, ...lead] : lead);
      // From the motor, the run is turned: it leaves the motor and arrives on the board.
      return m === 0 ? { pts: [...whole].reverse(), head: i === 0 } : { pts: whole, head: true };
    });
  }
  if (!runs.length) return null;
  const main = runs[0].pts;
  const [first, last] = [main[0], main[main.length - 1]];
  const [far, near] = chip.way === "in" ? [first, last] : [last, first];
  return { key: chipKey(chip), from, to, runs, said: chip.said, far, near };
}

/** Every chip of the open door that can be drawn on this product, each saying what its chip
 *  says: the figure, the way and the other block ("48 V, 33.1 A ← budget"). */
export function linksOf(s: SceneModel, chips: Chip[]): Link[] {
  return chips.flatMap((c) => {
    const l = linkOf(s, c);
    return l ? [{ ...l, said: `${l.said} ${c.way === "in" ? "←" : "→"} ${c.other.replace(/_/g, " ")}` }] : [];
  });
}
