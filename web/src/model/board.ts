// The power board, laid out from the design's stages on the board this product is really built
// with (forms in boardform.ts, each product's in its own file): its outline, round or ring or
// rectangular, one board or a stack or a set side by side; each role's parts in their area. A
// stage that is not in the design is not on the board: a drive fed from a DC bus has no front end.

import { Builder } from "./build";
import type { V3 } from "./build";
import type { Art } from "./boardart";
import { frameOf, zoneCentre, zonePoint } from "./boardform";
import type { BoardForm, Outline, Panel, Role, Zone } from "./boardform";
import { lay } from "./layout";
import type { Item, Laid } from "./layout";
import type { PkgClass } from "./packages";
import {
  auxItems,
  bridgeItem,
  capItems,
  controlItems,
  driverItem,
  filterItems,
  fuseItem,
  inletItem,
  magnetItem,
  padsItem,
  passivesItem,
  sensorItems,
  shuntItem,
  switchItem,
  terminalItem,
} from "./roles";

/** One stage on the board: its switches, its magnetics, its inlet's ways. */
export interface StageSpec {
  id: string;
  switches?: number;
  magnet?: "choke" | "transformer" | "filter";
  inlet?: number;
  /** The words on its inlet's silkscreen. */
  inletWords?: string;
}

/** What the board is built from: its stages in order, its packaging, and the counts that set it. */
export interface BoardInput {
  stages: StageSpec[];
  caps: number;
  pkg: PkgClass;
  positions: number;
  sink: boolean;
  aux: boolean;
  /** The output terminal: its ways and what it is marked. */
  out: { ways: number; words: string };
  /** The group the input terminal is drawn in (the source's door, or the board for a unit). */
  inputGroup: string;
}

export interface BoardBuilt {
  /** The picture's board: its frame's size, and its corner in the set's frame. */
  size: [number, number];
  artAt: V3;
  /** Each stage's switches (dies), in the drawing's order Q1, Q2, ... */
  dies: Record<string, V3[]>;
  nets: { kind: "power" | "gate" | "phase"; points: V3[] }[];
  /** Where the output's cable leaves the board, and where the input arrives. */
  out: { motor: V3; input: V3 };
  /** Where each stage's own inlet is (the array's, the chargers'). */
  inlets: Record<string, V3>;
  art: Art;
  /** Each board of the set: where it is, its outline, and the groups drawn on it. */
  panels: { at: V3; outline: Outline; groups: string[] }[];
}

const roleOf = (id: string): Role => (id === "source" || id === "input" ? "input" : (id as Role));

/** The parts of each role, from the design. */
function itemsOf(input: BoardInput, form: BoardForm, small: boolean): Map<Role, Item[][]> {
  const out = new Map<Role, Item[][]>();
  const add = (r: Role, items: Item[]) => out.set(r, [...(out.get(r) ?? []), items]);
  const g = input.inputGroup;
  const mains = input.stages.some((s) => s.id === "front_end" || s.magnet === "filter");
  add("input", form.wires ? [padsItem(g, 2, "input", "+ -")] : [terminalItem(g, 2, "input", "J1"), fuseItem(g)]);
  if (mains) add("filter", filterItems(g));
  let ref = 1;
  for (const s of input.stages) {
    const role = roleOf(s.id);
    if (role === "input") continue;
    if (role === "link") add("link", capItems(input.caps, form.caps));
    else {
      const zs = zonesOf(form, role);
      for (let i = 0; i < Math.max(1, zs.length); i++)
        add(role, stageItems(s, input, ref, i === 0, zs[i]?.kind === "arc", form.cooled === "housing"));
    }
    ref += 2;
  }
  if (input.aux) add("aux", auxItems());
  add("control", [...controlItems(small), ...(form.sensor === "encoder" ? sensorItems("encoder") : [])]);
  if (form.sensor === "hall") add("sense", sensorItems("hall"));
  const last = [...input.stages].reverse().find((s) => (s.switches ?? 0) > 0)?.id ?? "inverter";
  const o = input.out;
  add("out", [form.wires ? padsItem(last, o.ways, "out", o.words) : terminalItem(last, o.ways, "out", o.words)]);
  return out;
}

/** What leads a stage on its board, once: its inlet, its rectifier, its magnetics. */
function headItems(s: StageSpec, ref: number): Item[] {
  const items: Item[] = [];
  if (s.inlet) items.push(inletItem(s.id, s.inlet, s.inletWords ?? ""));
  if (s.id === "front_end") items.push(bridgeItem(s.id));
  if (s.magnet) items.push(magnetItem(s.id, s.magnet, ref));
  return items;
}

/** A switching stage's parts: its inlet, its rectifier, its magnetics, its switches and driver. */
function stageItems(
  s: StageSpec,
  input: BoardInput,
  ref: number,
  first: boolean,
  round: boolean,
  housing: boolean,
): Item[] {
  const items = first ? headItems(s, ref) : [];
  const n = s.switches ?? 0;
  if (!n) return items;
  // Round a shaft, each leg is set on its own, as such boards are laid out: a half bridge a phase.
  const legs = round && input.pkg !== "module" && n > 2 && n % 2 === 0 ? n / 2 : 1;
  // Where the housing is the heatsink (through a pad under the board), no heatsink stands on it.
  const sink = input.sink && !housing;
  const sw = { n: n / legs, pkg: input.pkg, positions: Math.min(input.positions, n / legs), sink };
  // Each leg with its shunt beside it, as such boards are laid: switches, then the leg's sense.
  for (let k = 0; k < legs; k++) {
    items.push(switchItem(s.id, sw, ref + 2 * k));
    if (legs > 1) items.push(shuntItem(s.id));
  }
  if (legs === 1 && n >= 4) items.push(shuntItem(s.id));
  items.push(driverItem(s.id, n, ref), passivesItem(s.id, Math.min(12, n * 2)));
  return items;
}

const zonesOf = (form: BoardForm, r: Role): Zone[] => {
  const z = form.zones[r];
  return z ? (Array.isArray(z) ? z : [z]) : [];
};

/** The panel a role is laid on: the one that lists it, else the picture's board. */
const panelOf = (form: BoardForm, r: Role): Panel =>
  form.panels.find((p) => p.roles.includes(r)) ?? form.panels.find((p) => p.art) ?? form.panels[0];

/** A board's plate: a rectangle, a disc, or a ring, as thick as a board or a cold plate. */
function plate(b: Builder, o: Outline, metal: boolean, solid: boolean, group: string): void {
  const t = metal ? 10 : 1.6;
  b.in(group, 0);
  if (o.kind === "rect") {
    b.box([0, 0, -t], [o.w, o.d, t], solid);
    return;
  }
  b.cyl([o.r, o.r, -t], o.r, t, "z", solid);
  if (o.hole > 0) for (const z of [0, -t]) b.circle([o.r, o.r, z], o.hole, "z", 32);
}

const add = (a: V3, p: V3): V3 => [a[0] + p[0], a[1] + p[1], a[2] + p[2]];

/** Every role's parts laid on its panel; each role's laid parts, in the set's frame. */
function layAll(b: Builder, input: BoardInput, form: BoardForm, art: Art): Map<Role, Laid> {
  const artPanel = form.panels.find((p) => p.art) ?? form.panels[0];
  const small = Math.max(...frameOf(artPanel.outline)) < 90;
  const items = itemsOf(input, form, small);
  const out = new Map<Role, Laid>();
  const origin = b.origin;
  for (const [role, groups] of items) {
    const panel = panelOf(form, role);
    const zones = zonesOf(form, role);
    b.origin = b.at(panel.at);
    groups.forEach((g, i) => {
      const z = zones[i] ?? zones[0] ?? zonesOf(form, "link")[0];
      if (!z) return;
      const laid = lay(b, panel === artPanel ? art : null, panel.outline, z, g, form.parts ?? 1);
      const was = out.get(role) ?? { dies: [], anchors: {} };
      was.dies.push(...laid.dies.map((d) => add(panel.at, d)));
      for (const [k, p] of Object.entries(laid.anchors)) was.anchors[k] = add(panel.at, p);
      out.set(role, was);
    });
    b.origin = origin;
  }
  return out;
}

/** The board, built from the design's stages into `b` on this product's form. */
export function buildBoard(b: Builder, input: BoardInput, form: BoardForm, art: Art): BoardBuilt {
  const origin = b.origin;
  const artOf = form.panels.find((q) => q.art) ?? form.panels[0];
  form.panels.forEach((p, i) => {
    b.origin = b.at(p.at);
    // Only the picture's board hides what is behind it: a stack's other boards are seen through.
    plate(b, p.outline, p.plate === "metal", p === artOf, plateGroup(form, i));
    b.origin = origin;
  });
  const artPanel = form.panels.find((p) => p.art) ?? form.panels[0];
  const [w, d] = frameOf(artPanel.outline);
  Object.assign(art, { width: w, depth: d, outline: artPanel.outline });
  b.origin = b.at(artPanel.at);
  b.in("board", 1);
  for (const [x, y] of form.holes) {
    b.circle([x, y, 0.05], 1.8, "z", 16);
    art.holes.push([x, y]);
  }
  b.origin = origin;
  const laid = layAll(b, input, form, art);
  const dies: Record<string, V3[]> = {};
  for (const s of input.stages) {
    const r = laid.get(roleOf(s.id));
    if (r && (s.switches ?? 0) > 0) dies[s.id] = r.dies;
  }
  art.dies = Object.values(dies).flat().length;
  const inlets: Record<string, V3> = {};
  for (const r of laid.values())
    for (const [k, p] of Object.entries(r.anchors)) if (k.startsWith("inlet:")) inlets[k.slice(6)] = p;
  const at = (r: Role, name: string): V3 | undefined => laid.get(r)?.anchors[name];
  const input0 = at("input", "input") ?? [0, 0, 0];
  const motor = at("out", "out") ?? [w, d / 2, 0];
  const nets = netsOf(form, input, input0, motor, at("control", "control"), art);
  const panels = form.panels.map((p, i) => ({
    at: p.at,
    outline: p.outline,
    groups: [plateGroup(form, i), ...groupsOn(form, p, input)],
  }));
  return { size: [w, d], artAt: artPanel.at, dies, nets, out: { motor, input: input0 }, inlets, art, panels };
}

/** The group a panel's plate is drawn in: the picture's board is "board", the others their own. */
export const plateGroup = (form: BoardForm, i: number): string =>
  form.panels[i] === (form.panels.find((q) => q.art) ?? form.panels[0]) ? "board" : `board${i}`;

/** The groups of the parts laid on a panel, for this design. */
function groupsOn(form: BoardForm, p: Panel, input: BoardInput): string[] {
  const last = [...input.stages].reverse().find((s) => (s.switches ?? 0) > 0)?.id ?? "inverter";
  const has = new Set(input.stages.map((s) => roleOf(s.id)));
  const out = new Set<string>();
  for (const r of [
    "input",
    "filter",
    "front_end",
    "solar",
    "charger",
    "boost",
    "link",
    "inverter",
    "aux",
    "control",
    "sense",
    "out",
  ] as Role[]) {
    if (panelOf(form, r) !== p) continue;
    if (r === "input" || r === "filter") out.add(input.inputGroup);
    else if (r === "control" || r === "sense") out.add("control");
    else if (r === "aux") out.add("aux");
    else if (r === "out") out.add(last);
    else if (has.has(r)) out.add(r);
  }
  return [...out];
}

/** A role's centre in the set's frame, a little above its panel. */
function centreOf(form: BoardForm, r: Role): V3 | undefined {
  const z = zonesOf(form, r)[0];
  if (!z) return undefined;
  const p = panelOf(form, r);
  const [x, y] = zoneCentre(p.outline, z);
  return [p.at[0] + x, p.at[1] + y, p.at[2] + 0.1];
}

/** The nets: the bus from the input by the link to the last stage, the gates from the controller,
 *  the output to its terminal; on the picture's board, also drawn on its copper. */
function netsOf(form: BoardForm, input: BoardInput, from: V3, motor: V3, ctl: V3 | undefined, art: Art) {
  const last = [...input.stages].reverse().find((s) => (s.switches ?? 0) > 0)?.id ?? "inverter";
  const stage = centreOf(form, roleOf(last)) ?? motor;
  const link = centreOf(form, "link") ?? stage;
  const control = ctl ?? centreOf(form, "control") ?? stage;
  const lift = (p: V3): V3 => [p[0], p[1], p[2] + 0.1];
  const nets: BoardBuilt["nets"] = [
    { kind: "power", points: [from, link, stage].map(lift) },
    { kind: "gate", points: [control, stage].map(lift) },
    { kind: "phase", points: [stage, motor].map(lift) },
  ];
  const artPanel = form.panels.find((p) => p.art) ?? form.panels[0];
  const z0 = artPanel.at[2];
  for (const n of nets) {
    if (!n.points.every((p) => Math.abs(p[2] - z0) < 12)) continue;
    const pts = n.points.map(([x, y]): [number, number] => [x - artPanel.at[0], y - artPanel.at[1]]);
    art.traces.push({
      points: pts,
      width: n.kind === "gate" ? 0.6 : 3.5,
      kind: n.kind === "gate" ? "signal" : "power",
    });
  }
  for (const r of ["front_end", "solar", "charger", "boost", "inverter", "link"] as Role[])
    if (panelOf(form, r) === artPanel) for (const z of zonesOf(form, r)) art.planes.push(planeOf(artPanel.outline, z));
  return nets;
}

/** A zone's box on the board, for its copper plane. */
function planeOf(o: Outline, z: Zone): { x: number; y: number; w: number; d: number } {
  const pts = [0, 0.25, 0.5, 0.75, 1].flatMap((u) => [zonePoint(o, z, u, 0), zonePoint(o, z, u, 1)]);
  const xs = pts.map((p) => p[0]);
  const ys = pts.map((p) => p[1]);
  const [x, y] = [Math.min(...xs), Math.min(...ys)];
  return { x, y, w: Math.max(...xs) - x, d: Math.max(...ys) - y };
}
