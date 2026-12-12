// The battery power unit's answer, on the answer step and only there: what it delivers, for how
// long and what it meets first, in the one vocabulary. Under the headline, the unit's line with
// each stage's mark; the places the stages meet, the failures first; each stage with what it
// asks; then the unit over time, through time and its controllers as C, each a press away. Each
// finding is said with its stage, and its fix is one press from the box that changes it.

import { escape, sentence, tied } from "../format";
import { icon } from "../icons";
import { LOAD, MOTOR, DESIGN, SUPPLY } from "../steps";
import { app } from "../store";
import { verdictMarkup, verdictText, verdictWords } from "../verdictwords";
import type { VerdictPart, VerdictWords } from "../verdictwords";
import { readout } from "../views/html";
import { unitLine } from "./line";
import { held, timeShown, unitFinal, unitName } from "./journey";
import { since, tick } from "../elapsed";
import { chips } from "../stageparts";
import { partsPress } from "../views/partspress";
import { stageFold } from "../views/stageparts";
import { suppliesFold } from "../views/supplies";
import { besideFault, busStageChart, chargerChart, inverterChart } from "./charts";

/** The stages whose part is chosen on the Parts step, by the chip they are under. */
const chipIds = (): Set<string> => new Set(chips().map((c) => c.id));
import type { Interaction, Level, UnitAnswer, UnitFile, UnitKeyFigures } from "./types";
import { unitDay } from "./day";
import { bankFix, bankHome } from "./bank";
import { unitMovedLine } from "./charts";
import { levelPress, shownAt } from "../views/answerlevel";
import { askedSaid } from "../views/restson";

/** The box that changes what each place the stages meet asks of the unit. */
const MEET_BOX: Record<string, string> = {
  back: "load.back_kw",
  start: "load.motor_kw",
  bus: "boost.v_bus",
  heat: "air.hot",
  unbalance: "load.unbalance",
  charge: "chargers.inlet_kw",
  twelve: "aux.battery_ah",
  backup: "grid.backup_kw",
  grid_current: "output.rated_kva",
  switch_over: "grid.backup_kw",
};

/** The box that changes what a stage's check is about, by its topic (power/system.py): a pack
 *  over its current, under its cut-off voltage, a bus it cannot hold, power back it cannot take;
 *  a converter over its voltage or its temperature. */
const TOPIC_BOX: Record<string, Record<string, string>> = {
  pack: { current: "pack.i_discharge", voltage: "pack.series", bus: "boost.v_bus", "power back": "pack.i_charge" },
  boost: { voltage: "boost.v_bus", temperature: "air.hot", bus: "boost.v_bus" },
  inverter: { voltage: "boost.v_bus", temperature: "air.hot", bus: "boost.v_bus" },
  aux: { voltage: "boost.v_bus", temperature: "air.hot", bus: "boost.v_bus" },
  charger: { temperature: "air.hot", voltage: "pack.series" },
  solar: { bus: "solar.series", window: "solar.series", current: "solar.strings", temperature: "solar.hot" },
};

/** Where a stage's check is put right: by its topic, else the stage's own load or rating. */
export const boxOf = (stage: string, topic: string): string | undefined =>
  TOPIC_BOX[stage]?.[topic] ?? STAGE_BOX[stage];

/** The box that changes each stage's own load or rating. */
const STAGE_BOX: Record<string, string> = {
  pack: "pack.series",
  boost: "boost.v_bus",
  inverter: "output.rated_kva",
  aux: "aux.watts",
  charger: "chargers.kw",
  solar: "solar.series",
};

/** The step each section of the unit is set on: the boost on the power path, the rest under the duty. */
const SECTION_STEP: Record<string, number> = {
  boost: DESIGN,
  load: MOTOR,
  output: MOTOR,
  pack: SUPPLY,
  chargers: SUPPLY,
  aux: SUPPLY,
  air: LOAD,
  cells_cold: LOAD,
  home: MOTOR,
  grid: MOTOR,
  solar: LOAD,
};

export const stepOfBox = (box: string): number => SECTION_STEP[box.split(".")[0]] ?? MOTOR;

/** The press to the box a finding's fix is in, named for its finding to a screen reader. */
const fix = (box: string | undefined, of: string): string =>
  box
    ? ` <button type="button" class="link to-path" data-unit-go="${escape(box)}">` +
      `${icon("arrow-left")}Change it<span class="sr-only">: ${escape(of)}</span></button>`
    : "";

/** The stages' own names, as the findings are prefixed with them. */
const STAGE_NAME: Record<string, string> = {
  pack: "Battery",
  boost: "Boost",
  inverter: "AC inverter",
  aux: "12 V supply",
  charger: "Chargers",
  solar: "Solar stage",
};

/** What the unit's answer asks of it: the places the stages meet and the stages' own checks
 *  short of a pass, each with its stage and the box that changes it. */
interface Asked {
  level: Level;
  head: string;
  said: string;
  box: string | undefined;
  /** The stage a stage's own check is of: its part is a press away. */
  stage?: string;
}

function asked(a: UnitAnswer): Asked[] {
  const meets = a.interactions
    .filter((x) => x.level !== "ok")
    .map((x) => ({ level: x.level, head: x.title, said: x.said, box: MEET_BOX[x.id] }));
  const own = a.stages.flatMap((s) =>
    s.checks
      .filter((c) => c.level !== "ok")
      .map((c) => ({
        level: c.level,
        head: `${STAGE_NAME[s.id] ?? sentence(s.name)} · ${sentence(c.topic)}`,
        said: c.message,
        box: boxOf(s.id, c.topic),
        stage: s.id,
      })),
  );
  return [...meets, ...own];
}

const ORDER: Record<Level, number> = { fail: 0, undecided: 1, caution: 2, ok: 3 };

/** The design actions the answer holds: every caution of a stage's checks and of the places
 *  the stages meet; a case that asks a change where nothing else does (nearly empty, cold, in
 *  hot air) is one more. A unit at caution has one at least: it "passes with a caution". */
export function actionsOf(a: UnitAnswer): number {
  const counted =
    a.interactions.filter((x) => x.level === "caution").length +
    a.stages.reduce((n, s) => n + s.checks.filter((c) => c.level === "caution").length, 0);
  const cases = (a.cases ?? []).some((c) => c.level === "caution") ? 1 : 0;
  const all = counted || cases;
  return a.level === "caution" ? Math.max(all, 1) : all;
}

/** The unit's verdict in the one vocabulary: a unit at caution passes with its design actions,
 *  never a plain pass. */
export function unitWords(a: UnitAnswer): VerdictWords {
  return verdictWords({ level: a.level === "caution" ? "ok" : a.level, actions: actionsOf(a) });
}

/** The usual unit's answer is an example's, until a figure of it is the user's. */
const isExample = (): boolean => !app.state.unitOwn;

/** What the verdict rests on while the unit is the application's own: said in the headline's
 *  words as a drive's is ("on an assumed drive"). */
/** What the verdict rests on, said under it: an assumed unit, and an example's parts, as a drive's are. */
const assumedSaid = (): VerdictPart[] => {
  const asked = askedSaid();
  if (asked.length) return asked;
  return [
    ...(app.state.unitOwn ? [] : [{ text: "on an assumed unit", tone: "ink-2" as const }]),
    ...(isExample() ? [{ text: "example parts", tone: "ink-2" as const }] : []),
  ];
};

/** The unit the verdict is on while it is the application's own: its figures in one line, said
 *  to be assumed, with the one press to set your own (the drives' row, D273 and D274). */
export function unitAssumedRow(): string {
  const u = app.state.unit;
  if (!u || app.state.unitOwn || askedSaid().length) return "";
  const figures = `${u.load.kw} kW at ${u.output.v_ll} V · ${u.pack.series} cells, ${u.pack.capacity} Ah`;
  const go =
    `<button type="button" class="ghost set-drive" data-step="${MOTOR}">` +
    `Set your unit${icon("arrow-right")}</button>`;
  return `<div class="assumed-row"><p>${tied(figures)}: <b>assumed</b>.</p>${go}</div>`;
}

/** The verdict as a screen reader is told it: with "Example:" and what it rests on, as the headline. */
export function unitSpoken(): string {
  const w = unitSaid();
  return w ? verdictText(w, assumedSaid()) : "";
}

/** The verdict as the strip and the bar say it, once it is final. */
export function unitSaid(): VerdictWords | null {
  return unitFinal() && held.answer ? unitWords(held.answer) : null;
}

/** The answer in two parts: the box of level 0 (its verdict, its line, its one figure and the
 *  press under it) and what that press opens. */
export interface UnitAnswerParts {
  top: string;
  rest: string;
}

/** What the press under the box opens: the rest of the answer, kept unseen until it is asked for. */
const depth = (inner: string, stale = false): string =>
  `<div id="unit-depth" class="answer-depth${stale ? " is-stale" : ""}" data-level-body="1"` +
  `${stale ? ' aria-busy="true" inert' : ""}${shownAt(1)}>${inner}</div>`;

/** While the answer is worked out: no verdict word, and the seconds counted. */
function working(): UnitAnswerParts {
  // The count moves on wherever it is drawn again: back to the step while it works, too.
  tick();
  // Shaped as the answer will be (the unit named, its word's place held, what it rests on), with
  // what is worked out said where its limit line will be, and the press's place held under it.
  const rests = assumedSaid()
    .map((p) => `<span class="v-sep"> · </span><span class="v-tail tone-${p.tone}">${escape(p.text)}</span>`)
    .join("");
  const top =
    `<div class="verdict-head unit-head answer-box state-working">` +
    `<p class="verdict-line is-held"><span class="v-said">${icon("rotate-clockwise")}` +
    `<span class="v-name">${escape(unitName())}: </span><span class="v-word word-held" aria-hidden="true"></span>` +
    `${rests}</span></p>` +
    `<p class="first-line working-said" role="status">${icon("rotate-clockwise")}` +
    `<span>Working out the whole unit</span>` +
    `<span class="since-quiet"> · ${since(held.started)}</span></p>` +
    `${heroRuns(held.early)}<div class="level-held" aria-hidden="true"></div></div>`;
  // The key figures hold their places, so that nothing under them moves when the answer comes;
  // each is filled as it is found, a figure with no verdict word (D270). The rest of the answer
  // comes under them: its place is held a screen deep, so that what follows it is not moved in
  // view when it lands.
  const rest = depth(
    `${unitAssumedRow()}${keyFigures(held.early)}<div class="answer-pending" aria-hidden="true"></div>`,
  );
  return { top, rest };
}

/** The line under the headline: the first thing to act on, with its stage and its fix; else what it delivers. */
function firstLine(a: UnitAnswer): string {
  const first = asked(a).sort((p, q) => ORDER[p.level] - ORDER[q.level])[0];
  if (first) {
    const tone = first.level === "fail" ? "fail" : first.level === "undecided" ? "undecided" : "caution";
    const mark = tone === "fail" ? "circle-x" : tone === "undecided" ? "help-circle" : "alert-triangle";
    return (
      `<p class="first-line ${tone}">${icon(mark)}<span><b>${escape(first.head)}</b> ` +
      `${escape(sentence(first.said))}.</span>${fix(first.box, first.head)}</p>`
    );
  }
  // Nothing to act on: what it delivers is said whole under the headline; the line says only
  // what heat allows past the rating, where the engine found it.
  // With nothing found, the line keeps its place, empty, so that nothing under it moves.
  if (!a.first?.past) return `<p class="first-line quiet" aria-hidden="true"></p>`;
  const past =
    `Heat allows ${Math.round(a.first.past / 1e3)}\u00a0kW in ${a.unit.air.hot}\u00a0°C air; past that, the ` +
    `${escape(a.first.stage)} meets its ${escape(a.first.topic)} limit first.`;
  return `<p class="first-line quiet">${icon("info-circle")}<span>${past}</span></p>`;
}

/** Level 0: the box of the verdict over the whole unit, tinted by its state with its word; under
 *  it the first thing to act on, or the limit it meets, said whole; its one figure; the press. */
function headline(a: UnitAnswer): string {
  const w = unitWords(a);
  const example = isExample();
  // The unit is named, as a drive's part is; that its parts are examples is said under it.
  const name = `<span class="v-name">${escape(unitName())}: </span>`;
  const line =
    `<p class="verdict-line ${w.tone}${example ? " is-example" : ""}">` +
    `${verdictMarkup(w, assumedSaid(), "v-said", name)}</p>`;
  // An example's pass is tinted and said as one, as a drive's is.
  const tone = example && w.tone === "ok" ? "ok is-example" : w.tone;
  return (
    `<div class="verdict-head unit-head answer-box state-${tone}">${line}${firstLine(a)}` +
    `${heroRuns(a.figures)}${levelPress(1, "unit-depth")}</div>`
  );
}

/** What the unit delivers, said whole under its key figures. */
const delivers = (a: UnitAnswer): string => `<p class="unit-said">${escape(sentence(a.said).replace(/\.$/, ""))}.</p>`;

/** The one figure the verdict rests on, at level 0: how long it runs on one charge. Before the
 *  answer it is filled as it is found, with no verdict word (D270). */
function heroRuns(f: UnitKeyFigures | null): string {
  const off = f ? `not held at ${f.v_ll} V` : "\u00a0";
  const runs = readout(
    "Runs",
    f?.hours ? `${f.hours.toPrecision(3)} h` : "—",
    f?.hours ? `on one charge at ${f.kw} kW` : off,
  );
  return `<dl class="hero-figure unit-hero"${f ? "" : ` aria-hidden="true"`}>${runs}</dl>`;
}

/** The other key figures, at level 1: the answer's (air: the unit it was worked out for), or
 *  those found so far while it is worked out (null: none yet). One drawing for both, so that a
 *  figure reads the same before and after the answer lands; before it, a figure not found says
 *  nothing (no "not held": that judges, D270). */
function keyFigures(f: UnitKeyFigures | null, final?: { rated: number; hot: number }): string {
  const air = final ?? app.state.unit?.air ?? { rated: 0, hot: 0 };
  const off = final && f ? `not held at ${f.v_ll} V` : "\u00a0";
  return (
    `<dl class="key-figures unit-figures"${f ? "" : ` aria-hidden="true"`}>` +
    readout(
      "Cells to outlets",
      f?.efficiency ? `${(100 * f.efficiency).toFixed(1)} %` : "—",
      f?.efficiency ? `half charged, ${air.rated} °C air` : off,
    ) +
    holdsHot(f, air.hot) +
    `</dl>`
  );
}

const kwSaid = (x: number) => `${Number(x.toPrecision(3))} kW`;

/** What the unit holds in hot air, nearly empty: its rating where it holds that, else what it
 *  holds of it; nothing said before the search has found it. */
function holdsHot(f: UnitKeyFigures | null, hot: number): string {
  const found = f?.held_kw;
  if (f === null || found === undefined) return readout("Holds in hot air", "—", "\u00a0");
  const full = found >= f.rated_kw;
  const holds = full ? f.rated_kw : found;
  const said = full ? "its rating" : `of ${kwSaid(f.rated_kw)} rated`;
  return readout("Holds in hot air", holds >= 0.5 ? kwSaid(holds) : "—", `${said}, nearly empty in ${hot} °C air`);
}

const LEVEL_ICON: Record<Level, string> = {
  fail: "circle-x",
  undecided: "help-circle",
  caution: "alert-triangle",
  ok: "circle-check",
};
const LEVEL_WORD: Record<Level, string> = {
  fail: "Ruled out",
  undecided: "Undecided",
  caution: "Needs a change",
  ok: "Passes",
};

const meet = (x: Interaction, a: UnitAnswer) =>
  `<li class="unit-finding" data-level="${x.level}"><span class="tone-${x.level}">${icon(LEVEL_ICON[x.level])}` +
  `<span class="sr-only">${LEVEL_WORD[x.level]}: </span></span><span><b>${escape(x.title)}.</b> ` +
  `${escape(sentence(x.said))}.${x.level === "ok" ? "" : fix(MEET_BOX[x.id], x.title)}${bankFix(x, a)}` +
  `${x.id === bankHome(a) ? unitMovedLine(a, "bus") : ""}</span></li>`;

/** The places the stages meet: what fails or is not judged first, the rest folded and counted. */
function meets(a: UnitAnswer): string {
  const sorted = [...a.interactions].sort((p, q) => ORDER[p.level] - ORDER[q.level]);
  const open = sorted.filter((x) => x.level !== "ok");
  const pass = sorted.filter((x) => x.level === "ok");
  const folded = pass.length
    ? `<details class="unit-pass" data-fold="unit-meets-pass"${open.length ? "" : " open"}><summary>` +
      `${icon("circle-check")}${pass.length} of ${sorted.length} hold</summary>` +
      `<ul class="unit-findings">${pass.map((x) => meet(x, a)).join("")}</ul></details>`
    : "";
  return (
    `<section class="unit-section" aria-labelledby="unit-meet"><h3 id="unit-meet">Where the stages meet</h3>` +
    (open.length ? `<ul class="unit-findings">${open.map((x) => meet(x, a)).join("")}</ul>` : "") +
    folded +
    `</section>`
  );
}

/** Each stage's own checks short of a pass, prefixed with its stage, each with its fix. */
function stageFindings(a: UnitAnswer): string {
  const own = asked(a).filter((x) => x.head.includes(" · "));
  if (!own.length) return "";
  const row = (x: Asked) =>
    `<li class="unit-finding" data-level="${x.level}"><span class="tone-${x.level}">${icon(LEVEL_ICON[x.level])}` +
    `</span><span><b>${escape(x.head)}</b> ${escape(sentence(x.said))}.${fix(x.box, x.head)}` +
    `${x.stage && chipIds().has(x.stage) ? partsPress(x.stage, x.head) : ""}</span></li>`;
  return `<ul class="unit-findings">${own.map(row).join("")}</ul>`;
}

const SPELL: Record<number, string> = { 10: "10 s", 60: "A minute", 600: "10 minutes", 3600: "An hour" };

/** What it holds for each spell in hot air, and what stops it just past that. */
function overTime(a: UnitAnswer): string {
  const spells = a.figures.spells;
  if (!spells.length) return "";
  const rows = spells
    .map((s) => {
      const over = s.kw >= a.figures.rated_kw;
      const stop = s.limit
        ? `the ${escape(s.limit.stage)}'s ${escape(s.limit.topic)}`
        : "nothing up to three times its rating";
      return (
        `<tr><th scope="row">${SPELL[s.seconds] ?? `${s.seconds} s`}</th>` +
        `<td class="num">${Number(s.kw.toPrecision(3))} kW</td>` +
        `<td class="num ${over ? "" : "tone-fail"}">${Math.round((100 * s.kw) / a.figures.rated_kw)} %</td>` +
        `<td>${stop}</td></tr>`
      );
    })
    .join("");
  return (
    `<details class="more unit-section" data-fold="unit-over-time"><summary>${icon("clock")}Over time` +
    `<span class="quiet">what it holds for 10 s to an hour</span></summary>` +
    `<div class="table-wrap"><table class="unit-stages unit-spells"><thead><tr><th scope="col">Held for</th>` +
    `<th scope="col" class="num">Load</th><th scope="col" class="num">Of its rating</th>` +
    `<th scope="col">Stopped by</th></tr></thead><tbody>${rows}</tbody></table></div>` +
    `<p class="quiet">Nearly empty, cells at ${a.unit.cells_cold} °C, ${a.unit.air.hot} °C air, from its rating with ` +
    `the heatsinks settled; they warm in about ${a.unit.air.sink_minutes ?? 5} minutes.</p>` +
    `<p class="quiet">Junctions are taken to have no thermal capacity, so the 10 s load is, if anything, low.</p>` +
    `</details>`
  );
}

/** A volume in the unit a reader would measure it with: litres from one up, cm³ under. */
const room = (m3: number): string => (m3 >= 1e-3 ? `${(1e3 * m3).toFixed(1)} L` : `${(1e6 * m3).toFixed(0)} cm³`);

/** Each stage's inductors and transformer: what each is built on, what it loses, how far it
 *  rises over the air and the room it takes. A stage's loss above counts theirs. */
function passivesTable(a: UnitAnswer): string {
  const rows = a.stages
    .flatMap((s) => (s.passives ?? []).map((w) => ({ stage: STAGE_NAME[s.id] ?? sentence(s.name), w })))
    .map(
      ({ stage, w }) =>
        `<tr><th scope="row">${escape(stage)}: ${escape(w.count > 1 ? `${w.count} × ${w.name}` : w.name)}</th>` +
        `<td>${escape(w.core)}, ${escape(w.material)}</td>` +
        `<td class="num">${w.loss.toFixed(w.loss < 10 ? 1 : 0)} W</td><td class="num">${w.rise.toFixed(0)} K</td>` +
        `<td class="num">${room(w.volume)}</td></tr>`,
    )
    .join("");
  if (!rows) return "";
  return (
    `<h4 class="unit-sub" id="unit-passives-h">Inductors, transformers and capacitors</h4>` +
    `<div class="table-wrap"><table class="unit-stages unit-passives" aria-labelledby="unit-passives-h"><thead><tr>` +
    `<th scope="col">Part</th><th scope="col">Proposed on</th><th scope="col" class="num">Lost</th>` +
    `<th scope="col" class="num">Rise</th><th scope="col" class="num">Room</th></tr></thead>` +
    `<tbody>${rows}</tbody></table></div>` +
    `<p class="quiet">Built for the rated power, on cores and materials by the usual figures of their class. ` +
    `Each stage's loss above counts them.</p>`
  );
}

/** The unit's own control supplies, folded under its stages: what they draw from the pack, each rail. */
function ownSupplies(a: UnitAnswer): string {
  const s = a.stages.find((x) => x.id === "supplies");
  if (!s?.rails) return "";
  const lost = s.rails.reduce((sum, r) => sum + (r.loss ?? 0), 0);
  return suppliesFold(
    { said: s.said, drawn: s.loss, loss: lost, rails: s.rails, sequence: s.sequence },
    "unit-supplies",
  );
}

/** Each stage at the usual case: its part, what it loses, its efficiency and its hottest junction. */
function stagesTable(a: UnitAnswer): string {
  const rows = a.stages
    .map(
      (s) =>
        `<tr><th scope="row">${escape(STAGE_NAME[s.id] ?? sentence(s.name))}</th><td>${escape(s.part)}</td>` +
        `<td class="num">${s.loss.toFixed(0)} W</td>` +
        `<td class="num">${s.efficiency ? (100 * s.efficiency).toFixed(2) + " %" : "—"}</td>` +
        `<td class="num">${s.tj_peak ? s.tj_peak.toFixed(0) + " °C" : "—"}</td></tr>`,
    )
    .join("");
  return (
    `<section class="unit-section" aria-labelledby="unit-stages-h"><h3 id="unit-stages-h">Each stage</h3>` +
    stageFindings(a) +
    `<div class="table-wrap"><table class="unit-stages"><thead><tr><th scope="col">Stage</th>` +
    `<th scope="col">Part</th><th scope="col" class="num">Lost</th><th scope="col" class="num">Efficiency</th>` +
    `<th scope="col" class="num">Junction</th></tr></thead><tbody>${rows}</tbody></table></div>` +
    `<p class="quiet">Half charged, ${a.unit.air.rated} °C air. ` +
    `What each stage loses is drawn from the cells.</p>` +
    passivesTable(a) +
    busStageChart(a) +
    inverterChart(a) +
    chargerChart(a) +
    besideFault() +
    ownSupplies(a) +
    // Each stage's parts, ranked on its own duty with their levels: a fold each, asked when opened.
    `<div class="stage-folds">${chips()
      .map((c) => stageFold(c, unitFinal()))
      .join("")}</div></section>`
  );
}

/** Charging: from the AC point, on DC fast, and plugged in while it runs. */
function charging(a: UnitAnswer): string {
  const f = a.figures;
  if (f.charge_hours === null && f.fast_hours === null) return "";
  const h = (x: number | null) => (x ? `${x.toPrecision(3)} h` : "—");
  return (
    `<details class="more unit-section" data-fold="unit-charging"><summary>${icon("battery-charging")}Charging` +
    `<span class="quiet">${h(f.charge_hours)} from the AC point</span></summary><dl class="key-figures">` +
    readout("From the AC point", h(f.charge_hours), "empty to full") +
    readout("On DC fast", h(f.fast_hours), "the output stops while it charges") +
    readout(
      "Plugged in, running",
      f.plugged_hours ? h(f.plugged_hours) : "without end",
      f.endless_kw ? `without end up to ${Number(f.endless_kw.toPrecision(3))} kW` : "",
    ) +
    `</dl></details>`
  );
}

/** Through time and the C, each a press away. */
function more(a: UnitAnswer, exported: string): string {
  const drawn = app.state.unit ? timeShown(app.state.unit) : "";
  const press =
    `<p class="quiet">The boost through a step to the full load, nearly empty and cold; the ` +
    `output through a step and a motor started across the line.</p>` +
    `<button type="button" class="ghost" data-unit-time>${icon("wave-sine")}Run through time</button>`;
  return (
    `<section id="unit-twin" class="unit-section" tabindex="-1" aria-labelledby="unit-time-h">` +
    `<h3 id="unit-time-h">Through time, in simulation</h3>` +
    `<div id="unit-time">${drawn || press}</div></section>` +
    `<div class="unit-export"><span class="quiet" id="unit-exported">${escape(exported)}</span>` +
    `<button type="button" class="${a.level === "fail" ? "ghost" : "primary"}" data-unit-export>` +
    `${icon("download")}Export the controllers as C</button></div>`
  );
}

/** The answer step's body: working while asked, the fault where none came, else the answer:
 *  its box first, and the rest a press under it. */
export function unitAnswer(exported: string): UnitAnswerParts {
  const u = app.state.unit;
  if (!u) return { top: "", rest: "" };
  if (held.fault) {
    const top =
      `<div class="fault" role="alert">${icon("info-circle")}<div><p><b>Not worked out.</b> ` +
      `${escape(sentence(held.fault))}.</p><p><button type="button" class="ghost" data-unit-retry>` +
      `${icon("rotate-clockwise")}Try again</button></p></div></div>`;
    return { top, rest: "" };
  }
  // Asked the first time: the head and the key figures hold their places (working()).
  if (!held.answer) return working();
  // Worked out again (a way taken, a figure changed): the answer before stays in its place in
  // the stale tone, not pressed, so that nothing under it moves, until the new one replaces it.
  if (!unitFinal()) return { top: working().top, rest: depth(answerRest(u, held.answer, exported), true) };
  return { top: headline(held.answer), rest: depth(answerRest(u, held.answer, exported)) };
}

/** Everything under the answer's box, for the unit as it was asked. */
function answerRest(u: UnitFile, a: UnitAnswer, exported: string): string {
  return (
    unitAssumedRow() +
    keyFigures(a.figures, a.unit.air) +
    delivers(a) +
    `<section class="path-answer"><h3>Power path</h3>${unitLine(u, a)}</section>` +
    meets(a) +
    // What it rests on, said once, under the places the stages meet.
    (a.assumed?.length ? `<p class="quiet unit-assumed">Assumed: ${a.assumed.map(escape).join("; ")}.</p>` : "") +
    unitDay(a) +
    stagesTable(a) +
    overTime(a) +
    charging(a) +
    more(a, exported)
  );
}
