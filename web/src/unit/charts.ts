// Each of the unit's stages against other ways of making it: a chart of loss against the room
// its passives take, each other way pressed to take it, what it moved said under the chart with
// the way back.

import { escape, sentence } from "../format";
import { app, ui } from "../store";
import { tradeHeld, tradeoff } from "../views/tradeoff";
import type { TradePoint } from "../views/tradeoff";
import { besideKept, besideOf, judgedAll, judgedKept, judgedOf } from "./beside";
import type { UnitAnswer, UnitBesidePoint, UnitVerdict } from "./types";

type Stage = "boost" | "inverter" | "charger";

/** The stage that holds the bus against other ways of making it: its own frequency, half and
 *  twice it, and bridges where they can be made. A point is pressed to take it; what it moved
 *  is said under the chart, with the way back. */
export function busStageChart(a: UnitAnswer): string {
  if (!a.unit.boost) return "";
  const kind = a.unit.boost.kind;
  const name = kind === "dab" ? "The dual active bridges" : kind === "cllc" ? "The CLLC bridges" : "The boost";
  return stageChart(a, "boost", {
    head: `${name}, against other ways of making it`,
    waiting: "the other ways of making the bus stage",
    what: "The stage that holds the bus",
    name: (b) => (b.taken || b.take ? takenName("boost", b) : compared(b)),
  });
}

/** A stage's chart, said and pressed. A way is pressed only once it is judged as the whole unit
 *  it makes (judgedOf): before, it is drawn lighter; where it does not pass, it says so with
 *  why. While another unit's points are worked out (a way just taken), the last chart stays
 *  where it was, dimmed and not pressed; before any, its place is held at its size. The line
 *  under it is the same in each state, so that nothing under it moves. */
function stageChart(
  a: UnitAnswer,
  stage: Stage,
  said: { head: string; waiting: string; what: string; name: (b: UnitBesidePoint) => string },
): string {
  const head = `<h4 class="unit-sub">${escape(said.head)}</h4>`;
  const now = besideOf(stage);
  const judging = !!now && !judgedAll() && !judgedKept.fault;
  const judgedLine = `<p class="small quiet trade-judged">${escape(judgingSaid(judging))}</p>`;
  const shown = now ?? besideKept.found?.[stage];
  const moved = unitMovedLine(a, stage);
  if (!shown?.length) return chartPlace(`${head}${tradeHeld(said.waiting)}${judgedLine}${moved}`, moved);
  const verdicts = now ? judgedOf(stage) : null;
  // On the last chart the way in use is the one just taken, where the unit is now made that way.
  const held = now ? undefined : shown.find(madeSo);
  const points: TradePoint[] = shown.map((b, i) => {
    const taken = held ? b === held : b.taken;
    const open = !!b.take && !taken;
    const v = verdicts?.[i];
    const fails = open ? failsOn(v) : undefined;
    return {
      id: open && v && !fails ? String(i) : "",
      name: v?.fix ? `${said.name(b)}, with ${v.fix.said}` : said.name(b),
      loss: b.loss, volume: b.volume, taken, parts: b.parts,
      fails, judging: open && !v,
    };
  }); // prettier-ignore
  const chart = tradeoff(points, said.what, now ? takePress(stage) : () => "", { stale: !now });
  if (!chart) return "";
  const busy = (what: string) => `<span class="sr-only" role="status">${escape(what)}</span>`;
  const was = `<div class="trade-was" aria-busy="true">${busy(`Working out ${said.waiting}.`)}${chart}</div>`;
  const status = judging ? busy("Judging each way as the whole unit it makes.") : "";
  const fault = judgedKept.fault && now ? busy(`The ways were not judged: ${judgedKept.fault}.`) : "";
  return chartPlace(`${head}${now ? chart : was}${status}${fault}${judgedLine}${moved}`, moved);
}

/** Whether the unit on the page is made as a point's taking would make it. */
function madeSo(b: UnitBesidePoint): boolean {
  const unit = app.state.unit as unknown as Record<string, Record<string, unknown> | null> | null;
  const sets = Object.entries(b.take ?? {});
  return sets.length > 0 && sets.every(([part, set]) => Object.entries(set).every(([k, v]) => unit?.[part]?.[k] === v));
}

/** A stage's chart and the lines under it, as one: the one a way was taken from (its moved line
 *  under it) is kept where it was read through the redraw when the unit's answer comes, however
 *  what is said above it changes (render.ts; the walk: 53 px). */
const chartPlace = (inner: string, moved: string): string =>
  `<div class="stage-chart${moved ? " has-moved" : ""}">${inner}</div>`;

/** The same line under a chart in each state, so that nothing under it moves; while the ways
 *  are judged, how far it has gone. */
const judgingSaid = (judging: boolean) =>
  judging && judgedKept.of ? `Judging each way as the whole unit: ${judgedKept.done} of ${judgedKept.of}` : JUDGED;

/** What fails the unit a way would make, where it does not pass. */
const failsOn = (v: UnitVerdict | null | undefined) =>
  v && (v.level === "fail" || v.level === "undecided") ? v.why || v.level : undefined;

const JUDGED = "Each way is judged as the whole unit before it can be taken.";
const khzOf = (hz: number) => String(Number((hz / 1000).toPrecision(3)));

/** The press that takes a point of a stage's chart, where it can be taken. */
const takePress = (stage: "boost" | "inverter" | "charger") => (p: TradePoint) =>
  p.id && !p.taken ? `data-unit-take="${escape(p.id)}" data-take-of="${stage}"` : "";

const BRIDGES: Record<number, string> = { 1: "one bridge", 2: "two bridges", 3: "three bridges", 4: "four bridges" };

/** A way of making a stage, named as its chart and the line under it say it. */
export function takenName(stage: "boost" | "inverter" | "charger", b: UnitBesidePoint): string {
  const khz = `${khzOf(b.f_sw)} kHz`;
  if (stage === "charger") return `${sentence(b.name)} at ${khz}`;
  if (stage === "inverter") {
    return b.name === "two-level" ? `Two levels at ${khz}` : `${b.name} legs at ${khz}${b.part ? `, ${b.part}` : ""}`;
  }
  if (b.kind === "boost" || (!b.kind && b.name === "boost")) return `Boost at ${khz}`;
  const count = b.bridges ? `, ${BRIDGES[b.bridges] ?? `${b.bridges} bridges`}` : "";
  return `${sentence(b.name)}${count} at ${khz}${b.part ? `, ${b.part}` : ""}`;
}
/** A way drawn to compare: its name and the part it is on. */
const compared = (b: UnitBesidePoint) => `${sentence(b.name)}${b.part ? `, ${b.part}` : ""}, compared`;

/** What a frequency taken from a stage's chart moved, with the way back: under that stage's chart. */
export function unitMovedLine(a: UnitAnswer, stage: "boost" | "inverter" | "charger" | "bus"): string {
  const m = ui.unitMoved;
  if (!m || m.stage !== stage || m.now !== JSON.stringify(app.state.unit)) return "";
  const pct = (e: number | null) => (e ? `${(100 * e).toFixed(2)} %` : "—");
  return (
    `<p class="small path-moved" role="status">${escape(m.what)}: from the cells to the outlets ` +
    `${pct(a.figures.efficiency)} (was ${pct(m.before)}). ` +
    `<button type="button" class="link" data-unit-khz-undo="1">Undo</button></p>`
  );
}

/** The inverter against other ways of making the output: its own frequency, half and twice it,
 *  and the other legs (two levels, T-type, NPC) on the made-up part that passes with the least
 *  loss. Each is pressed to take it, as the bus stage's. */
export function inverterChart(a: UnitAnswer): string {
  return stageChart(a, "inverter", {
    head: "The inverter, against other ways of making it",
    waiting: "the other ways of making the output",
    what: "The inverter",
    name: (b) => (b.taken || b.take ? takenName("inverter", b) : compared(b)),
  });
}

/** A charger's isolated stage against other ways of making it: as built, at half and twice its
 *  frequency, and as the other kind of bridge. Each is pressed to take it, as the bus stage's. */
export function chargerChart(a: UnitAnswer): string {
  if (!a.unit.chargers) return "";
  return stageChart(a, "charger", {
    head: "A charger's isolated stage, against other ways of making it",
    waiting: "the other ways of making a charger's isolated stage",
    what: "A charger's isolated stage",
    name: (b) => `${takenName("charger", b)}${b.taken || b.take ? "" : ", compared"}`,
  });
}

/** The other ways not worked out: said once, under where they would be. */
export function besideFault(): string {
  const f = besideKept.fault;
  return f ? `<p class="quiet small" role="status">The other ways were not worked out: ${escape(f)}.</p>` : "";
}
