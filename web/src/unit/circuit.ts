// A power product's circuit, drawn from its file: the array through its tracking stage and the
// battery through its DC/DC stage onto the DC bus with its capacitor, the inverter and its filter
// out to the home and grid or the outlets, the chargers into the battery, the 12 V side off the
// bus, and the controller that switches them. Only the stages the file has are drawn, each
// converter's box with the way it switches inside, and the figures on the wires are the file's and
// the engine's own. It leads the design, where the block whose door is open is drawn in the accent
// colour and the drawing closes in on it, eased, by a transform alone; and the answer, where each
// block carries its verdict.

import "./circuit.css";
import { escape } from "../format";
import type { BlockId } from "../views/blocks";
import { busV, dcdcKind, short } from "../views/unitblocks";
import * as sym from "./circuitsymbols";
import { BOX_H, BOX_W } from "./circuitsymbols";
import { moduleOf } from "./kinds";
import { sourcesNow } from "./sources";
import type { UnitAnswer, UnitFile } from "./types";
import { packOf } from "./why";

const W = 760;
const H = 430;
/** The rows: the array's, the battery's to the outlets, and what hangs under the bus. */
const TOP = 80;
const MID = 215;
const LOW = 350;
/** Along the battery's row: the battery, its stage, the bus's bar, the inverter and the outlets. */
const X = { battery: 62, dcdc: 210, bar: 340, inverter: 480, filter: 540, out: 690 };
/** The most the drawing closes in on the open block. */
const ZOOM = 1.6;

type Box = [number, number, number, number];

/** Where each block is on the drawing, its words with it: left, top, right, bottom. */
const BOUNDS: Record<string, Box> = {
  solar: [100, 30, 340, 150],
  battery: [28, 180, 250, 268],
  charger: [22, 228, 190, 420],
  dcdc: [160, 180, 340, 298],
  bus: [330, 150, 430, 285],
  inverter: [430, 178, 530, 298],
  output: [520, 172, 750, 288],
  aux: [340, 312, 660, 420],
  controller: [455, 36, 580, 88],
  control: [470, 79, 580, 186],
};

/** The blocks each block meets on a wire: seen whole beside it when its door is open. */
const BESIDE: Record<string, string[]> = {
  solar: ["bus"],
  battery: ["dcdc", "charger", "bus"],
  charger: ["battery"],
  dcdc: ["battery", "bus"],
  bus: ["solar", "battery", "dcdc", "inverter", "aux"],
  inverter: ["bus", "output", "control"],
  output: ["inverter"],
  aux: ["bus"],
  controller: ["control", "inverter"],
  control: ["controller", "inverter"],
};

/** The blocks the unit's file has a part of on the drawing. */
function drawnOf(u: UnitFile): string[] {
  const has: Record<string, boolean> = { solar: !!u.solar, charger: !!u.chargers, dcdc: !!u.boost, aux: !!u.aux };
  return Object.keys(BOUNDS).filter((b) => has[b] ?? true);
}

/** The open block with what it meets on a wire: all that stands at full weight, and in the frame. */
function inFrame(u: UnitFile, open: string): string[] {
  const drawn = drawnOf(u);
  if (!drawn.includes(open)) return [];
  // With no stage between them the battery meets the bus itself; with one, by the stage alone.
  const beside = BESIDE[open].filter((b) => !(u.boost && [open, b].sort().join() === "battery,bus"));
  return [open, ...beside.filter((b) => drawn.includes(b))];
}

/** The drawing's height: as far as what hangs under the bus, where the unit has any of it. */
const heightOf = (u: UnitFile): number => (u.aux || u.chargers ? H : 310);

const wire = (d: string): string => `<path class="wire" d="${d}"/>`;

/** A line of words: a part's name, or a figure on a wire. */
const text = (x: number, y: number, said: string, cls = "fig", anchor = "middle"): string =>
  `<text class="${cls}" x="${x}" y="${y}" text-anchor="${anchor}">${escape(said)}</text>`;

/** A converter's box about (x, y) with its symbol inside. */
const box = (x: number, y: number, inside: string): string =>
  `<rect class="box" x="${x - BOX_W / 2}" y="${y - BOX_H / 2}" width="${BOX_W}" height="${BOX_H}" rx="3"/>${inside}`;

interface Drawn {
  u: UnitFile;
  a: UnitAnswer | null;
  open: string;
  /** The open block and what it meets: the rest steps back. */
  near: string[];
  /** Each block's verdict, once the answer is in. */
  tones: Record<string, string>;
}

/** A verdict's mark: a ring with a tick, a stroke or a cross, in the verdict's colour. */
const MARKS: Record<string, string> = {
  ok: "M-3 0l2 2l4 -4",
  caution: "M0 -3v3M0 2.4v0.2",
  fail: "M-2.5 -2.5l5 5M2.5 -2.5l-5 5",
};
const WORDS: Record<string, string> = { ok: "passes", caution: "needs a change", fail: "ruled out" };

/** Where each block's verdict is marked: at the corner of its part. */
const MARK_AT: Record<string, [number, number]> = {
  solar: [300, TOP - 30],
  battery: [54, MID - 26],
  charger: [170, LOW - 30],
  dcdc: [250, MID - 30],
  bus: [X.bar + 78, MID - 48],
  inverter: [520, MID - 30],
  output: [X.out + 16, MID - 20],
  aux: [480, LOW - 30],
  controller: [500, 46],
};

/** A block's part of the drawing: lit where its door is open, pressed to open it, and marked
 *  with its verdict once the answer has one for it. */
function part(d: Drawn, id: BlockId, inner: string): string {
  const tone = d.tones[id] ?? "";
  const dim = d.near.length && !d.near.includes(id) ? " is-dim" : "";
  const cls = `c-block${d.open === id ? " is-open" : ""}${dim}${MARKS[tone] ? ` is-${tone}` : ""}`;
  const at = MARK_AT[id];
  const mark =
    MARKS[tone] && at
      ? `<g class="c-mark" transform="translate(${at[0]} ${at[1]})"><title>${WORDS[tone]}</title>` +
        `<circle r="7"/><path d="${MARKS[tone]}"/></g>`
      : "";
  return `<g class="${cls}" data-block-go="${id}">${inner}${mark}</g>`;
}

/** The stages of the answer each block's loss is read from. */
const STAGE: Record<string, string> = { solar: "solar", battery: "pack", charger: "charger", dcdc: "boost" };

function stageOf(a: UnitAnswer | null, id: string) {
  return a?.stages.find((s) => s.id === (STAGE[id] ?? id));
}

/** What a stage loses, once the answer has it, under its name. */
function lost(d: Drawn, id: string, x: number, y: number): string {
  const s = stageOf(d.a, id);
  if (!s || !(s.loss > 0)) return "";
  return text(x, y, `${short(s.loss)} W lost`, "fig quiet");
}

/** The array, its tracking stage and its wire onto the bus. */
function solar(d: Drawn): string {
  const s = d.u.solar;
  if (!s) return "";
  const found = sourcesNow(d.u).found?.solar?.figures;
  const count = Number(s.series) * Number(s.strings);
  const kw = found?.kw ?? (count * (moduleOf(s.module)?.w ?? 0)) / 1000;
  const x = 260;
  return part(
    d,
    "solar",
    sym.moduleSym(150, TOP) +
      wire(`M174 ${TOP}H${x - BOX_W / 2}M${x + BOX_W / 2} ${TOP}H${X.bar}`) +
      box(x, TOP, sym.boostSym(x, TOP)) +
      text(150, TOP + 34, `${count} modules`, "name") +
      text(150, TOP + 48, `${short(kw)} kW`) +
      (found ? text(197, TOP - 8, `${short(found.v_mp)} V`) : "") +
      text(x, TOP + 46, "Tracking DC/DC", "name") +
      lost(d, "solar", x, TOP + 60),
  );
}

/** The battery on its row, and the chargers into it from the AC point. */
function battery(d: Drawn): string {
  const { u } = d;
  const pack = packOf(u);
  const to = u.boost ? X.dcdc - BOX_W / 2 : X.bar;
  const amps = (u.load.kw * 1000) / pack.v;
  const cells =
    sym.batterySym(X.battery, MID) +
    wire(`M${X.battery + 15} ${MID}H${to}`) +
    text(X.battery, MID + 30, "Battery", "name") +
    text(X.battery, MID + 44, `${short(pack.kwh)} kWh`) +
    text(u.boost ? 125 : 200, MID - 8, `${short(pack.v)} V · ${short(amps)} A`);
  if (!u.chargers) return part(d, "battery", cells);
  const x = 130;
  const chargers =
    sym.acSym(44, LOW) +
    wire(`M60 ${LOW}H${x - BOX_W / 2}M${x} ${LOW - BOX_H / 2}V${MID}`) +
    box(x, LOW, sym.rectifierSym(x, LOW)) +
    text(x, LOW + 46, "Chargers", "name") +
    text(x, LOW + 60, `${u.chargers.count} × ${short(Number(u.chargers.kw))} kW`);
  return part(d, "battery", cells) + part(d, "charger", chargers);
}

/** The stage between the battery and the bus, drawn as the way it is made. */
function dcdc(d: Drawn): string {
  const b = d.u.boost;
  if (!b) return "";
  const kind = String(b.kind ?? "boost");
  const inside = kind === "boost" ? sym.boostSym(X.dcdc, MID) : sym.bridgedSym(X.dcdc, MID, kind === "cllc");
  return part(
    d,
    "dcdc",
    box(X.dcdc, MID, inside) +
      wire(`M${X.dcdc + BOX_W / 2} ${MID}H${X.bar}`) +
      text(X.dcdc, MID + 46, `DC/DC · ${dcdcKind(d.u).toLowerCase()}`, "name") +
      text(X.dcdc, MID + 60, `${short(Number(b.f_sw) / 1000)} kHz`) +
      lost(d, "dcdc", X.dcdc, MID + 74),
  );
}

/** The bus: its bar as far as what hangs on it, its capacitor, and the resistor where it has one. */
function bus(d: Drawn): string {
  const { u } = d;
  const top = u.solar ? TOP : MID - 34;
  const low = u.aux ? LOW : MID + 34;
  const resistor = u.pack.absorber === "resistor" ? sym.resistorSym(410, MID) : "";
  return part(
    d,
    "bus",
    `<path class="bar" d="M${X.bar} ${top - 12}V${low + 12}"/>` +
      wire(`M${X.bar} ${MID}H${X.inverter - BOX_W / 2}`) +
      sym.capSym(378, MID) +
      resistor +
      text(X.bar + 10, MID - 44, `${short(busV(u))} V bus`, "name", "start"),
  );
}

/** The inverter, with the controller over it and the gate signals between them. */
function inverter(d: Drawn): string {
  const { u } = d;
  const x = X.inverter;
  const khz = `${short(Number(u.inverter.f_sw) / 1000)} kHz`;
  return (
    part(
      d,
      "inverter",
      box(x, MID, sym.bridgeSym(x, MID)) +
        text(x, MID + 46, "AC inverter", "name") +
        text(x, MID + 60, `${short(u.output.rated_kva)} kVA`) +
        lost(d, "inverter", x, MID + 74),
    ) +
    part(d, "controller", sym.chipSym(x, 62) + text(x + 24, 66, "Controller", "name", "start")) +
    part(
      d,
      "control",
      `<path class="gate" d="M${x} 79V${MID - BOX_H / 2}"/>` + text(x + 8, 136, `${khz} PWM`, "fig", "start"),
    )
  );
}

/** The filter and what it gives: the home and the grid, or the outlets. */
function output(d: Drawn): string {
  const { u } = d;
  const from = X.inverter + BOX_W / 2;
  const end = u.grid ? sym.acSym(X.out, MID) + sym.homeSym(X.out - 46, MID - 26) : sym.outletSym(X.out, MID);
  return part(
    d,
    "output",
    wire(`M${from} ${MID}H${X.filter}M${X.filter + 40} ${MID}H${X.out - 16}`) +
      sym.inductorSym(X.filter, MID) +
      sym.capSym(610, MID) +
      end +
      text(X.filter + 20, MID - 14, "LC filter", "name") +
      text(X.out, MID + 34, u.grid ? "Home and grid" : "AC outlets", "name") +
      text(X.out, MID + 48, `${short(u.output.v_ll)} V · ${short(u.output.f)} Hz`) +
      text(X.out, MID + 62, `${short(d.a?.figures.kw ?? u.load.kw)} kW`),
  );
}

/** The 12 V side: its stage off the bus and the battery it keeps. */
function aux(d: Drawn): string {
  const a = d.u.aux;
  if (!a) return "";
  const x = 440;
  return part(
    d,
    "aux",
    wire(`M${X.bar} ${LOW}H${x - BOX_W / 2}M${x + BOX_W / 2} ${LOW}H576`) +
      box(x, LOW, sym.flybackSym(x, LOW)) +
      sym.batteryEndSym(590, LOW) +
      text(x, LOW + 46, "12 V DC/DC", "name") +
      text(x, LOW + 60, `${short(Number(a.watts))} W`) +
      text(600, LOW + 34, `12 V · ${short(Number(a.battery_ah))} Ah`),
  );
}

/** The transform that brings the open block and what it meets wholly into the frame, as close
 *  as fits them, kept inside the drawing's edges. */
function closeIn(u: UnitFile, open: string): string {
  const boxes = inFrame(u, open).map((b) => BOUNDS[b]);
  if (!boxes.length) return "translate(0px, 0px) scale(1)";
  const tall = heightOf(u);
  const [x0, y0] = [0, 1].map((k) => Math.min(...boxes.map((b) => b[k])) - 12);
  const [x1, y1] = [2, 3].map((k) => Math.min(k === 2 ? W : tall, Math.max(...boxes.map((b) => b[k])) + 12));
  const k = Math.max(1, Math.min(ZOOM, W / (x1 - x0), tall / (y1 - y0)));
  const within = (mid: number, size: number) => Math.min(0, Math.max(size - k * size, size / 2 - k * mid));
  const [tx, ty] = [within((x0 + x1) / 2, W), within((y0 + y1) / 2, tall)];
  return `translate(${tx.toFixed(1)}px, ${ty.toFixed(1)}px) scale(${k.toFixed(3)})`;
}

/** The drawing in words. */
function drawn(u: UnitFile): string {
  const parts = [
    u.solar ? "a solar array through its tracking stage" : "",
    `a battery${u.boost ? ` through a ${dcdcKind(u).toLowerCase()} stage` : ""}`,
  ].filter(Boolean);
  const hung = [u.chargers ? "chargers into the battery" : "", u.aux ? "a 12 V side" : ""].filter(Boolean);
  return (
    `The circuit: ${parts.join(" and ")} onto a ${short(busV(u))} V bus, an inverter and its filter making ` +
    `${short(u.output.v_ll)} V at ${short(u.output.f)} Hz${hung.length ? `, with ${hung.join(" and ")}` : ""}.`
  );
}

/** The circuit of the unit as it stands, closed in on the block whose door is open. */
export function unitCircuit(
  u: UnitFile,
  a: UnitAnswer | null,
  open: string,
  tones: Record<string, string> = {},
): string {
  const d: Drawn = { u, a, open, near: inFrame(u, open), tones };
  const tall = heightOf(u);
  const all = [bus, solar, battery, dcdc, inverter, output, aux].map((draw) => draw(d)).join("");
  return (
    `<svg class="schematic unit-circuit" viewBox="0 0 ${W} ${tall}" role="img" aria-label="${escape(drawn(u))}">` +
    `<g class="c-zoom" style="transform:${closeIn(u, open)}">${all}</g></svg>`
  );
}
