// Parts for every stage that switches (D292): the stages of the power path that hold a switch,
// each with its part chosen in its class and ranked on its own duty. A drive's inverter keeps
// its own Parts step; the front end of a drive on the mains, and each stage of the battery power
// unit, are ranked by the engine (`/api/front-end/parts`, `/api/unit/parts`), the proposed part
// first, at most five shown. What the user chooses is kept where the answer reads it: the front
// end's in `conditions.fe_device`, the unit's in its own file. Nothing is judged here: the
// ranking's figures are the stage's, and the answer judges the parts chosen.

import { asked as frontEndAsked, frontEndNow } from "./actions/frontend";
import { Refused } from "./api";
import { send } from "./api/transport";
import { schedule } from "./engine";
import { dedupe, UNIT_SLOT, usualSlot } from "./stagekeep";
import { save } from "./state";
import { isStageRail } from "./supplyown";
import { DESIGN, DEVICE, RESULTS } from "./steps";
import { app, draw, ui, underTest } from "./store";
import { unitOn, usualNow, usualUnit } from "./unit/journey";
import type { Level } from "./unit/types";

/** One part as a stage's ranking gives it: its figures on the stage's duty, its class note,
 *  and why it cannot be where it cannot. */
export interface RankedPart {
  id: string;
  name: string;
  technology: string;
  v_max: number;
  current: boolean;
  note: string | null;
  level: Level;
  loss?: number;
  efficiency?: number | null;
  tj_peak?: number | null;
  tj_max?: number | null;
  checks?: { level: Level; topic: string; message: string }[];
  refused?: string;
}

/** A stage's ranking: its class, the duty it is ranked on, the part proposed and the parts. */
export interface Ranking {
  class?: string;
  duty?: string;
  proposed: string | null;
  parts: RankedPart[];
  switches?: boolean;
  topology?: string;
}

/** The most parts a stage shows, and the engine ranks when they are named. */
export const MOST = 5;
/** The most parts of one's own a stage keeps in its ranking, the latest first. */
const MOST_OWN = 3;

/** A chip of the Parts step: a stage of the line that holds switches, and the ranked lists it
 *  shows (the 12 V supply's two sides under one chip). */
export interface StageChip {
  id: string;
  name: string;
  lists: string[];
}

/** The name of each ranked list as the page says it. */
export const LIST_NAME: Record<string, string> = {
  front_end: "Front end",
  inverter: "AC inverter",
  boost: "Boost",
  aux: "Bus side",
  aux_low: "12 V side",
  charger: "Chargers",
};

/** The chip of the drive's inverter: today's Parts step, unchanged under it. */
export const DRIVE_INVERTER = "inverter";

/** The front end of a drive on the mains switches: its circuit is not a plain rectifier. */
export function frontSwitches(): boolean {
  if (app.state.supply !== "mains" || unitOn()) return false;
  const a = frontEndNow();
  if (!a || a === "asking" || a instanceof Refused) return false;
  return !!a.choices.find((c) => c.id === a.chosen)?.shapes;
}

/** The front end's chip is shown: its circuit switches, or a part of its own is chosen (the way
 *  back to the inverter's part is under it, even once the circuit switches nothing). */
const frontChip = (): boolean => frontSwitches() || (!unitOn() && !!app.state.conditions.fe_device);

/** The stages that hold switches, in the line's order. */
export function chips(): StageChip[] {
  const u = app.state.unit;
  if (u) {
    return [
      ...(u.boost ? [{ id: "boost", name: "Boost", lists: ["boost"] }] : []),
      { id: "inverter", name: "AC inverter", lists: ["inverter"] },
      ...(u.aux ? [{ id: "aux", name: "12 V supply", lists: ["aux", "aux_low"] }] : []),
      ...(u.chargers ? [{ id: "charger", name: "Chargers", lists: ["charger"] }] : []),
    ];
  }
  return [
    { id: DRIVE_INVERTER, name: "Inverter", lists: [] },
    ...(frontChip() ? [{ id: "front_end", name: "Front end", lists: ["front_end"] }] : []),
  ];
}

/** The chip the Parts step shows: the one pressed, where the path still has it, else the first. */
export function chipNow(): StageChip {
  const all = chips();
  return all.find((c) => c.id === ui.partsStage) ?? all[0];
}

/** The chip a ranked list is under. */
export const chipOf = (list: string): string => (list === "aux_low" ? "aux" : list);

let askingUsual = false;

/** The usual unit, where it has come; else it is asked once, and the page drawn when it comes. */
function usualSoon(): ReturnType<typeof usualNow> {
  const usual = usualNow();
  if (usual || askingUsual) return usual;
  askingUsual = true;
  usualUnit().then(
    () => {
      askingUsual = false;
      draw.panel(true);
    },
    () => {
      askingUsual = false;
    },
  );
  return null;
}

/** The part a list has in use: the unit's file's (an empty slot is the usual unit's part), or
 *  the front end's own (else the inverter's). */
export function inUse(list: string): string {
  const u = app.state.unit;
  if (u) {
    const [section, key] = UNIT_SLOT[list] ?? [];
    const at = section ? (u[section] as Record<string, unknown> | null) : null;
    if (!at) return "";
    return (typeof at[key] === "string" && at[key]) || usualSlot(usualSoon(), list);
  }
  return app.state.conditions.fe_device || underTest() || "";
}

/** The part the list came with: the usual unit's, or none chosen for the front end. Not known
 *  while the usual unit has not come (after a reload): it is asked, and no dot is claimed. */
function untouched(list: string): boolean {
  const u = app.state.unit;
  if (!u) return list === "front_end" ? !app.state.conditions.fe_device : true;
  const usual = usualSoon();
  if (!usual) return false;
  const [section, key] = UNIT_SLOT[list];
  const was = usual[section] as Record<string, unknown> | null;
  return !was || was[key] === inUse(list);
}

/** What the engine said, or is working out, for one question. */
interface Asked {
  asking: boolean;
  answer?: Ranking;
  refused?: Refused;
  fault?: string;
}

const answers = new Map<string, Asked>();
/** The rows each list showed last: kept in view while a newer ranking is worked out. */
const shownLast = new Map<string, RankedPart[]>();

/** Nothing of the rankings before is kept: a whole new state is put in place. */
export function forgetRankings(): void {
  answers.clear();
  shownLast.clear();
}

/** The question a list's ranking is: its route, the body sent, and the key it is kept by. The
 *  unit's key leaves out the list's own part, which the ranking puts in turn: choosing among its
 *  parts asks nothing again. */
function question(list: string, devices: string[] | null): { route: string; body: unknown; key: string } | null {
  const u = app.state.unit;
  if (u) {
    const body = { ...structuredClone(u), stage: list, ...(devices ? { devices } : {}) };
    const [section, key] = UNIT_SLOT[list];
    const blank = structuredClone(body) as unknown as Record<string, Record<string, unknown> | null>;
    if (blank[section]) blank[section][key] = "";
    return { route: "/api/unit/parts", body, key: `unit:${JSON.stringify(blank)}` };
  }
  const now = frontEndAsked();
  if (!now) return null;
  const front = (now.body.front_end ?? {}) as Record<string, unknown>;
  const body = { ...now.body, front_end: { ...front, ...(devices ? { devices } : {}) } };
  return { route: "/api/front-end/parts", body, key: `fe:${JSON.stringify(body)}` };
}

/** Ask once for a question: the page is drawn again when it is answered. */
function ask(q: { route: string; body: unknown; key: string }): Asked {
  const had = answers.get(q.key);
  if (had) return had;
  const entry: Asked = { asking: true };
  answers.set(q.key, entry);
  send<Ranking>(q.route, q.body).then(
    (answer) => {
      Object.assign(entry, { asking: false, answer });
      landed();
    },
    (e: unknown) => {
      entry.asking = false;
      if (e instanceof Refused) entry.refused = e;
      else entry.fault = e instanceof Error && e.message ? e.message : "the engine did not answer";
      landed();
    },
  );
  return entry;
}

function landed(): void {
  const at = app.state.step;
  if (at === DEVICE || at === RESULTS) draw.panel(true);
}

/** A list's ranking as it can be shown now. */
export interface ListView {
  list: string;
  /** The ranking the class and the proposal are read from (every made-up part ranked). */
  base: Ranking | null;
  /** The rows shown: at most five, the part in use and the parts brought among them. */
  rows: RankedPart[];
  proposed: string | null;
  inUse: string;
  asking: boolean;
  refused: Refused | null;
  fault: string | null;
}

/** The parts brought for a list, the latest first. */
export const ownFor = (list: string): string[] => [...(app.state.stageOwn[list] ?? [])].reverse().slice(0, MOST_OWN);

/** The first five of a ranking, with the part in use kept among them. */
function topFive(parts: RankedPart[], use: string): RankedPart[] {
  const top = parts.slice(0, MOST);
  const mine = parts.find((r) => r.id === use);
  if (!mine || top.includes(mine)) return top;
  return [...top.slice(0, MOST - 1), mine];
}

/** The list's ranking: the made-up parts ranked first; then, where a part in use or brought is
 *  not among them, those parts with the best of the first, at most five. */
export function listView(list: string): ListView {
  const use = inUse(list);
  const empty: ListView = {
    list,
    base: null,
    rows: shownLast.get(list) ?? [],
    proposed: null,
    inUse: use,
    asking: true,
    refused: null,
    fault: null,
  };
  const q = question(list, null);
  if (!q) return { ...empty, asking: false };
  const base = ask(q);
  if (!base.answer) {
    // Refused or not worked out: the rows shown before are of another question, and go.
    const rows = base.asking ? empty.rows : [];
    return { ...empty, rows, asking: base.asking, refused: base.refused ?? null, fault: base.fault ?? null };
  }
  const ranked = base.answer;
  const shown = withOwn(list, ranked, use);
  if (!shown.asking && !shown.refused && !shown.fault) shownLast.set(list, shown.rows);
  return { list, base: ranked, proposed: ranked.proposed, inUse: use, ...shown };
}

/** The rows of a list's ranking, with the parts in use and brought ranked among them where the
 *  made-up parts' ranking does not hold them. */
function withOwn(list: string, ranked: Ranking, use: string): Pick<ListView, "rows" | "asking" | "refused" | "fault"> {
  const own = ownFor(list);
  const rows = topFive(ranked.parts, use);
  if (!own.length && (!use || ranked.parts.some((r) => r.id === use)))
    return { rows, asking: false, refused: null, fault: null };
  const devices = dedupe([...own, use, ranked.proposed ?? "", ...ranked.parts.map((r) => r.id)]).slice(0, MOST);
  const more = ask(question(list, devices)!);
  const said = { asking: more.asking, refused: more.refused ?? null, fault: more.fault ?? null };
  if (more.answer) return { ...said, rows: more.answer.parts.slice(0, MOST) };
  // While it is worked out, the last rows stay, dimmed; refused or not worked out, the ranking
  // of the made-up parts, which is current, stands.
  return { ...said, rows: more.asking ? (shownLast.get(list) ?? rows) : rows };
}

/** The view of a list where it has been asked, without asking: what the chips read. */
function peek(list: string): Ranking | null {
  const q = question(list, null);
  return q ? (answers.get(q.key)?.answer ?? null) : null;
}

/** Whether a chip's part is still the one proposed: as the ranking proposes where it has come,
 *  else as the design came (the application's part, the usual unit's). */
export function stillProposed(chip: StageChip): boolean {
  const { state } = app;
  if (chip.id === DRIVE_INVERTER && !state.unit) return !!state.application && underTest() === state.application;
  return chip.lists.every((list) => {
    const ranked = peek(list);
    return ranked?.proposed ? inUse(list) === ranked.proposed : untouched(list);
  });
}

/** A ranking the engine could not give is asked again on the next drawing. */
export function retryRankings(): void {
  for (const [key, entry] of answers) if (entry.fault) answers.delete(key);
  draw.panel(true);
}

/** A part chosen for a list: kept where the answer reads it. Nothing is asked until the answer,
 *  except, for a drive, what the drive's inputs always ask as they change. */
export function useStagePart(list: string, id: string): void {
  const { state } = app;
  const u = state.unit;
  if (u) {
    const [section, key] = UNIT_SLOT[list] ?? [];
    const at = section ? (u[section] as Record<string, unknown> | null) : null;
    if (!at) return;
    at[key] = id;
    state.unitOwn = true;
  } else if (list === "front_end") {
    state.conditions.fe_device = id;
  } else return;
  ui.unsaved = !save(state);
  if (!u) schedule();
  draw.panel(true);
  draw.rail();
  draw.stage();
}

/** A part brought for a list: it joins that list's ranking, and can be used from there. */
export function joinStage(list: string, id: string): void {
  const { state } = app;
  const before = state.stageOwn[list] ?? [];
  state.stageOwn = { ...state.stageOwn, [list]: [...before.filter((x) => x !== id), id] };
  // Brought for a part of a supply rail's power stage, it is that part from then on.
  const [stage, rail, role] = list.split(":");
  if (stage === SUPPLY_LIST && isStageRail(rail) && (role === "switch" || role === "rectifier")) {
    state.railOwn.parts[rail][role] = id;
    ui.stageOwnFor = "";
    schedule();
  }
  ui.unsaved = !save(state);
}

/** The lists a supply rail's parts are brought under: "supply:<rail>:<switch or rectifier>". */
export const SUPPLY_LIST = "supply";

/** The list a part being brought is for: the one whose "Try your own part" is open on the Parts
 *  step, away from the drive's inverter; "" where a part brought is the drive's, as before. */
export function importFor(): string {
  if (app.state?.step === DESIGN && ui.stageOwnFor.startsWith(`${SUPPLY_LIST}:`)) return ui.stageOwnFor;
  if (app.state?.step !== DEVICE || !ui.stageOwnFor) return "";
  const chip = chipNow();
  return chip.lists.includes(ui.stageOwnFor) ? ui.stageOwnFor : "";
}
