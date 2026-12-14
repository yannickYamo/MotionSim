// A power product's doors on the design, one a block, each in the three actions: ours with why
// the block is what it is on this product (its "so what", from the unit's file), its figures as
// they stand, the kinds it is chosen among (the battery's cells, the array's modules) and how it
// is judged: the battery and the array at once on their own checks, every stage with the unit's
// answer. Modify opens the block's own inputs in the design's place; Import takes a part's file.

import "./unitdoors.css";
import { escape, sentence } from "../format";
import { icon } from "../icons";
import { DEVICE } from "../steps";
import { app } from "../store";
import { absorberChoice, boostChoice, number, sectionFields } from "../unit/fields";
import { moduleOf } from "../unit/kinds";
import { sourcesNow } from "../unit/sources";
import type { UnitAnswer, UnitFile } from "../unit/types";
import { packOf, unitWhy } from "../unit/why";
import { actsDoor } from "./blockacts";
import { fullSetup } from "./blocks";
import type { BlockId } from "./blocks";
import { controllerDoor } from "./controller";
import { checkList } from "./html";
import { levelMark } from "./pathline";
import { BUILT, JUDGED_BY, busV, dcdcKind, short, unitAnswer } from "./unitblocks";
import { cellChoice, moduleChoice } from "./unitkinds";

type Figures = [string, string][];

/** The "so what" each block says, by the stages of the unit's file it holds. */
const WHYS: Partial<Record<BlockId, string[]>> = {
  solar: ["solar"],
  battery: ["pack"],
  charger: ["charger"],
  dcdc: ["boost"],
  bus: ["bus", "resistor"],
  inverter: ["inverter"],
  output: ["loads"],
  aux: ["aux"],
  control: ["control"],
};

/** The block's sentences on this unit: the first is its reason, any other is said under it. */
const whys = (id: BlockId, u: UnitFile): string[] =>
  (WHYS[id] ?? [])
    .filter((stage) => stage !== "resistor" || u.pack.absorber === "resistor")
    .map((stage) => unitWhy(u, stage))
    .filter((w): w is string => !!w);

const dl = (rows: Figures): string =>
  rows.length
    ? `<dl class="budget-carried unit-figures">` +
      `${rows.map(([name, value]) => `<div><dt>${escape(name)}</dt><dd>${escape(value)}</dd></div>`).join("")}</dl>`
    : "";

/** A stage's loss and efficiency at the usual case, once the answer has them. */
function lost(a: UnitAnswer | null, stage: string): Figures {
  const s = a?.stages.find((x) => x.id === stage);
  if (!s || !(s.loss > 0)) return [];
  const eff = s.efficiency ? ` · ${(100 * s.efficiency).toFixed(1)} %` : "";
  return [["Lost at the usual load", `${short(s.loss)} W${eff}`]];
}

const of = (v: number | undefined, unit: string): string => (v === undefined ? "–" : `${short(v)} ${unit}`);

/** The battery's figures as the engine found them; each row holds its place, a dash in it, until
 *  they are in, so nothing under them moves when they land. */
function packFigures(u: UnitFile): Figures {
  const f = sourcesNow(u).found?.pack.figures;
  return [
    ["Pack", f ? `${short(f.v_nominal)} V, from ${short(f.v_cut)} V cut off to ${short(f.v_full)} V full` : "–"],
    ["Holds, to its last tenth", of(f?.kwh, "kWh")],
    ["Resistance at 25 °C", of(f?.milliohm, "mΩ")],
    ["Counted to last", of(f?.cycles, "full cycles")],
  ];
}

/** The array's figures, held in their places the same way. */
function arrayFigures(u: UnitFile): Figures {
  const s = u.solar!;
  const f = sourcesNow(u).found?.solar?.figures;
  const kind = moduleOf(s.module);
  const strings = `${Number(s.strings)} string${Number(s.strings) === 1 ? "" : "s"} of ${Number(s.series)}`;
  return [
    ["Array", `${strings} × ${kind?.w ?? ""} W`],
    ["At its best", f ? `${short(f.kw)} kW at ${short(f.v_mp)} V, ${short(f.i_mp)} A` : "–"],
    [`Open circuit, cells at ${short(Number(s.cold))} °C`, of(f?.v_oc_cold, "V a string")],
    ["Lost in heat", `${short(-100 * (kind?.gamma_pmax ?? 0))} % of its power a kelvin`],
  ];
}

/** Each stage block's figures, from the unit's file. */
function stageFigures(id: BlockId, u: UnitFile): Figures {
  const pack = packOf(u);
  const bus = busV(u);
  if (id === "dcdc" && u.boost)
    return [
      ["Made as", `${dcdcKind(u)}, ${Number(u.boost.phases) || 1} in step`],
      ["Steps", `${short(pack.v)} V to ${short(bus)} V, ${short(bus / pack.v)} times`],
      ["Switches at", `${short(Number(u.boost.f_sw) / 1000)} kHz`],
    ];
  if (id === "bus")
    return [
      [
        "Bus",
        u.boost ? `${short(bus)} V, held by the ${dcdcKind(u).toLowerCase()}` : `about ${short(bus)} V, the pack's own`,
      ],
      [`For ${short(u.output.v_ll)} V line to line`, `${short(u.output.v_ll * Math.SQRT2)} V at the least`],
    ];
  if (id === "inverter")
    return [
      ["Makes", `${short(u.output.v_ll)} V, ${short(u.output.f)} Hz, ${short(u.output.rated_kva)} kVA`],
      ["Each phase carries", `${short((u.output.rated_kva * 1000) / (Math.sqrt(3) * u.output.v_ll))} A at its rating`],
      ["Switches at", `${short(Number(u.inverter.f_sw) / 1000)} kHz`],
    ];
  if (id === "output")
    return [
      ["Loads", `${short(u.load.kw)} kW at a power factor of ${short(u.load.pf)}, ${short(u.load.kw / u.load.pf)} kVA`],
    ];
  return [];
}

function figures(id: BlockId, u: UnitFile, a: UnitAnswer | null): string {
  const own = id === "battery" ? packFigures(u) : id === "solar" ? arrayFigures(u) : stageFigures(id, u);
  return dl([...own, ...(JUDGED_BY[id]?.stages ?? []).flatMap((stage) => lost(a, stage))]);
}

/** The filter's and the bus's own parts as the answer built them, each in its own words. */
function built(id: BlockId, a: UnitAnswer): string {
  const parts = a.stages.flatMap((s) => s.passives ?? []).filter((p) => BUILT[id]?.includes(p.id));
  const rows = parts.map((p) => `<li><b>${escape(sentence(p.name))}.</b> ${escape(sentence(p.said))}.</li>`);
  return rows.length ? `<ul class="plain small unit-built">${rows.join("")}</ul>` : "";
}

/** How the block is judged: by the answer once it is the unit's, each stage in its own words with
 *  its checks and each place it meets the others; before it, a source by its own checks. */
function judged(id: BlockId, u: UnitFile, a: UnitAnswer | null): string {
  if (a) {
    const by = JUDGED_BY[id];
    const stages = a.stages
      .filter((s) => by?.stages.includes(s.id))
      .map((s) => `<p class="small door-said">${escape(sentence(s.said))}.</p>${checkList(s.checks)}`);
    const meets = a.interactions
      .filter((x) => by?.meets.includes(x.id))
      .map((x) => `<li>${levelMark(x.level)}<span><b>${escape(x.title)}.</b> ${escape(sentence(x.said))}.</span></li>`);
    const list = meets.length ? `<ul class="small unit-meets">${meets.join("")}</ul>` : "";
    return stages.join("") + built(id, a) + list;
  }
  if (id !== "battery" && id !== "solar")
    return `<p class="small quiet">Judged with the answer, every stage at once.</p>`;
  const { found, fault } = sourcesNow(u);
  const own = id === "battery" ? found?.pack : found?.solar;
  if (fault) return `<p class="small quiet" role="status">Not worked out: ${escape(sentence(fault))}.</p>`;
  if (own?.refused) return `<p class="small tone-fail" role="status">${escape(sentence(own.refused))}.</p>`;
  return own ? checkList(own.checks) : `<p class="small quiet unit-checking">Checking its own figures</p>`;
}

const form = (inner: string): string => (inner ? `<form class="unit-form" novalidate>${inner}</form>` : "");

/** The sections of the unit's file each block's Modify sets. */
const SECTIONS: Partial<
  Record<BlockId, ("solar" | "pack" | "chargers" | "output" | "load" | "home" | "grid" | "aux")[]>
> = {
  solar: ["solar"],
  battery: ["pack"],
  charger: ["chargers"],
  inverter: ["output"],
  output: ["load", "home", "grid"],
  aux: ["aux"],
};

/** The blocks with switches of their own: their parts are compared on the parts' step. */
const PARTS: Partial<Record<BlockId, string>> = {
  solar: "Compare its tracking stage's parts",
  charger: "Compare its parts",
  dcdc: "Compare its parts",
  inverter: "Compare its parts",
  aux: "Compare its 12 V side's parts",
};

/** What Modify shows in place for a unit's block: its own inputs, each a figure of the unit's
 *  file, and the way to its parts. */
export function unitModify(id: BlockId): string {
  const u = app.state.unit!;
  const parts = PARTS[id] ? fullSetup(DEVICE, PARTS[id]) : "";
  if (id === "dcdc" && u.boost) {
    const phases = number("boost", { key: "phases", label: "In step", unit: "phases" }, u.boost.phases, false);
    return parts + form(`<fieldset class="unit-group"><legend>The stage</legend>${phases}</fieldset>`);
  }
  if (id === "bus")
    return form(
      `<fieldset class="unit-group unit-shape"><legend>Which stages can go?</legend>` +
        `${boostChoice(u)}${absorberChoice(u)}</fieldset>`,
    );
  return parts + form((SECTIONS[id] ?? []).map((section) => sectionFields(section, u)).join(""));
}

/** A stage's part, chosen on the parts' step: the press that leads to it there. */
const partOf = (id: BlockId): string =>
  PARTS[id]
    ? `<p class="door-more"><button type="button" class="link" data-parts-stage="${JUDGED_BY[id]!.stages[0]}">` +
      `Its part${icon("arrow-right")}</button></p>`
    : "";

const TAKE = "A part of your own for a stage, in its own file.";
const said = (words: string): string => `<p class="small door-said">${escape(words)}</p>`;

export function unitDoor(id: BlockId): string {
  const u = app.state.unit!;
  if (id === "controller") return controllerDoor();
  const [first, ...rest] = whys(id, u);
  if (id === "control")
    return (
      `<div class="block-ours"><p class="ours-why small">${first ?? ""}</p></div>` +
      said("Each stage's loop is written as C with the answer, with its figures.")
    );
  const a = unitAnswer();
  const kinds = id === "battery" ? cellChoice(u) : id === "solar" ? moduleChoice(u) : "";
  const keep =
    `<div class="unit-door" data-unit-door="${id}" data-fresh="${sourcesNow(u).fresh}">` +
    rest.map((r) => `<p class="small">${r}</p>`).join("") +
    `${figures(id, u, a)}${kinds}<div class="unit-judged">${judged(id, u, a)}</div>${partOf(id)}</div>`;
  const take = PARTS[id] ? TAKE : "";
  return actsDoor(
    id,
    { what: "", why: "", soWhat: first },
    { modify: "Set its figures here, filled with ours, nothing folded.", import: take },
    { keep, import: take ? said(take) + fullSetup(DEVICE, "Each stage's parts") : "" },
  );
}
