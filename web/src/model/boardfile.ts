// The user's own board drawn in the product, in place of the one we propose: its outline as
// its copper spans it, each part a box of its pads' extent at its place, raised by its kind (a switch,
// a can, an IC, a magnetic, a connector), and the top copper's tracks and pours on its picture. Each
// part is drawn in the group of the block it was found for (board/blocks.py on the engine), so the
// blocks found are lit as the proposed board's are. It is a picture of the board read; nothing is
// laid out here. The board is fitted to the product's slot, its proportions kept.

import type { Builder, V3 } from "./build";
import type { Art } from "./boardart";
import type { BoardBuilt } from "./board";
import { frameOf } from "./boardform";
import type { BoardForm } from "./boardform";
import type { BoardBlock, DrawnPart, Recognised } from "../board/types";

export type Drawing = Recognised["drawing"];

/** The scene's group each block's parts are drawn in: the doors of the proposed board. */
export const GROUP: Record<BoardBlock, string> = {
  switch: "inverter",
  budget: "link",
  front_end: "front_end",
  supply: "aux",
  controller: "control",
};

/** How tall each kind of part stands, mm. */
const HEIGHT: Record<DrawnPart["kind"], number> = {
  switch: 4.5,
  can: 12,
  ic: 1.6,
  magnetic: 5,
  connector: 9,
  small: 0.8,
};

const groupOf = (p: DrawnPart): string => (p.block ? GROUP[p.block] : "board");

/** Where the board sits in the product's slot: its corner, and the scale that fits it in. */
function fit(form: BoardForm, d: Drawing): { at: V3; k: number; frame: [number, number] } {
  const panel = form.panels.find((p) => p.art) ?? form.panels[0];
  const [fw, fd] = frameOf(panel.outline);
  // In a round board's slot, the square inside the circle.
  const [sw, sd] = panel.outline.kind === "round" ? [fw / Math.SQRT2, fd / Math.SQRT2] : [fw, fd];
  const { w, d: depth } = d.outline;
  const k = Math.min(sw / w, sd / depth);
  const at: V3 = [panel.at[0] + (fw - w * k) / 2, panel.at[1] + (fd - depth * k) / 2, panel.at[2]];
  return { at, k, frame: [w * k, depth * k] };
}

/** One part: a box, or a can, in its block's group; its copper and its name on the picture. */
function part(b: Builder, p: DrawnPart, k: number, art: Art): V3 {
  const [x, y, w, d] = [p.x * k, p.y * k, p.w * k, p.d * k];
  const h = HEIGHT[p.kind] * k;
  b.in(groupOf(p), p.kind === "small" ? 1 : 0);
  if (p.kind === "can") b.cyl([x + w / 2, y + d / 2, 0], Math.max(w, d) / 2, h);
  else b.box([x, y, 0], [w, d, h]);
  art.pours.push({ x, y, w, d });
  if (p.kind !== "small") art.silk.push({ text: p.ref, x: x + w / 2, y: y - 1.5 });
  return [x + w / 2, y + d / 2, h];
}

/** The centre of a block's parts on the board, in the board's frame, or none. */
function centre(parts: DrawnPart[], block: BoardBlock, k: number): V3 | undefined {
  const own = parts.filter((p) => p.block === block);
  if (!own.length) return undefined;
  const sum = own.reduce((s, p) => [s[0] + p.x + p.w / 2, s[1] + p.y + p.d / 2], [0, 0]);
  return [(sum[0] / own.length) * k, (sum[1] / own.length) * k, 0.1];
}

/** The top copper on the picture: tracks as traces, pours as planes. */
function copper(d: Drawing, k: number, art: Art): void {
  for (const [x1, y1, x2, y2, w] of d.tracks)
    art.traces.push({
      points: [
        [x1 * k, y1 * k],
        [x2 * k, y2 * k],
      ],
      width: Math.max(w * k, 0.2),
      kind: w >= 1 ? "power" : "signal",
    });
  for (const [x, y, w, dd] of d.pours) art.planes.push({ x: x * k, y: y * k, w: w * k, d: dd * k });
}

/** The user's board, built into `b` in the product's slot; the same shape as the proposed board's. */
export function buildFromFile(b: Builder, d: Drawing, form: BoardForm, art: Art, inputGroup: string): BoardBuilt {
  const { at, k, frame } = fit(form, d);
  const [w, depth] = frame;
  const origin = b.origin;
  b.origin = b.at(at);
  b.in("board", 0);
  b.box([0, 0, -1.6], [w, depth, 1.6], true);
  Object.assign(art, { width: w, depth, outline: { kind: "rect", w, d: depth } });
  const dies: V3[] = [];
  for (const p of d.parts) {
    const top = part(b, p, k, art);
    if (p.kind === "switch" && p.block === "switch") dies.push(top);
  }
  copper(d, k, art);
  b.origin = origin;
  const lift = (p: V3): V3 => [at[0] + p[0], at[1] + p[1], at[2] + p[2]];
  art.dies = dies.length;
  const stage = centre(d.parts, "switch", k) ?? [w / 2, depth / 2, 0.1];
  const input: V3 = [0, depth / 2, 0.1];
  const motor: V3 = [w, depth / 2, 0.1];
  const nets: BoardBuilt["nets"] = [
    { kind: "power", points: [input, centre(d.parts, "budget", k) ?? stage, stage].map(lift) },
    { kind: "gate", points: [centre(d.parts, "controller", k) ?? stage, stage].map(lift) },
    { kind: "phase", points: [stage, motor].map(lift) },
  ];
  const groups = [...new Set(["board", inputGroup, ...d.parts.map(groupOf)])];
  return {
    size: [w, depth],
    artAt: at,
    dies: { inverter: dies.map(lift) },
    nets,
    out: { motor: lift(motor), input: lift(input) },
    inlets: {},
    art,
    panels: [{ at, outline: { kind: "rect", w, d: depth }, groups }],
  };
}
