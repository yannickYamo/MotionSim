// The power path of the drive: asked of the engine for the design as it stands, and the DC
// link's parts set on or off by the user. Asked once for each question; the last answer stays
// in view, marked as being worked out, while the next is.

import { NotWorkedOut, Refused } from "../api";
import type { PathAnswer } from "../api";
import { motionRequest, request, save } from "../state";
import type { State } from "../state";
import { LINK_PARTS, linkRequest, suppliesInDesign } from "../link";
import type { LinkPart } from "../link";
import { DESIGN, RESULTS } from "../steps";
import { app, designNow, draw, focused, res, ui, underTest } from "../store";
import type { Entered, Moved } from "../store";
import { askPath } from "./pathask";
import { linkAwaited } from "./frontend";
// The Supply block's presses, with the rails' ways they take over, for the page's one table of presses.
export { SUPPLY_PRESSES } from "./supplyblock";

/** A path asked again this long after the engine could not be reached, on the next drawing. */
const RETRY_MS = 3000;

type Drawn = { i_rms: number; i_peak: number };

/** The design's own motion: the one on the drawing, unless another part is focused among
 *  several, when it is that part's and the design's is the one followed beside it. */
function designCycle(): unknown {
  const design = underTest();
  if (app.state.compare === "devices" && design && focused()?.id !== design) return res.cycles.get(design);
  return res.cycle;
}

/** The last current the design's motion drew, for the design it was drawn for: kept through a
 *  reload, so the path's figures are the ones that were on the page. */
const DRAWN = "motionsim.drawn.v1";
type LastDrawn = { of: string; drawn: Drawn } | null;
// Where there is no page (a check of the code alone) nothing is kept past the run.
const tab = (): Storage | undefined => (globalThis as { sessionStorage?: Storage }).sessionStorage;
let lastDrawn = JSON.parse(tab()?.getItem(DRAWN) ?? "null") as LastDrawn;
const keepDrawn = (kept: LastDrawn): void => {
  lastDrawn = kept;
  tab()?.setItem(DRAWN, JSON.stringify(kept));
};

/** The current the design's motion draws from the link, where it has been followed: the path's
 *  parts are judged on it, not on the design point's, whichever part is on the drawing. */
export function drawnNow(): Drawn | undefined {
  const cycle = designCycle();
  // The motion's answer carries it beside its traces (motion/follow.py `drawn`).
  const drawn = cycle && !(cycle instanceof Refused) ? (cycle as { drawn?: Drawn }).drawn : undefined;
  const of = `${underTest()}|${designNow()}`;
  if (drawn && (lastDrawn?.of !== of || lastDrawn.drawn !== drawn)) keepDrawn({ of, drawn });
  return drawn ?? (lastDrawn?.of === of ? lastDrawn.drawn : undefined);
}

/** On the answer, the design's motion is still being followed: the path waits for what it
 *  draws, and is asked once, with it, rather than once without and again with. */
function motionAwaited(): boolean {
  const c = focused();
  return app.state.step === RESULTS && res.cycle === null && !!c?.result && !res.blocked && !res.fault;
}

/** What the power path is asked with: the design, its part, the link's capacitance and
 *  precharge resistance as the motion takes them, the link's parts, and what the motion draws. */
export function pathRequest(state: State, device: string) {
  const { c_link, precharge } = motionRequest(state);
  const drawn = drawnNow();
  const ways = suppliesInDesign(state.railWays, state.rails, state.railOwn);
  return {
    ...request(state),
    device,
    c_link,
    precharge,
    link: linkRequest(state.link),
    ...ways,
    ...(drawn ? { drawn } : {}),
  };
}

/** What the path is worked out from, or nothing while there is no part for the inverter. */
function asked(): { key: string; body: unknown } | null {
  const device = underTest();
  if (!device) return null;
  const body = pathRequest(app.state, device);
  return { key: JSON.stringify(body), body };
}

/** The last path the engine gave: kept beside a refusal, so its parts can still be changed. */
export const kept = { path: null as PathAnswer | null };

/** The question last sent: an answer to an earlier one is dropped. */
let sent = "";

/** The power path as it can be shown now: the answer (or the refusal), whether a newer one is
 *  being worked out, and why none came where the engine could not be reached. */
export interface PathView {
  answer: PathAnswer | Refused | null;
  asking: boolean;
  fault: string | null;
}

/** Whether two questions draw the same line: the same supply feeding the same part. The answer to
 *  one stays in view while the other is worked out; any other line is not shown for a moment. */
function sameLine(a: string, b: string): boolean {
  const [x, y] = [a, b].map((k) => JSON.parse(k) as { supply?: unknown; device?: unknown });
  return x.supply === y.supply && x.device === y.device;
}

const viewOf = (p: NonNullable<typeof res.path>): PathView => ({
  answer: p.answer,
  asking: p.asking,
  fault: p.fault?.said ?? null,
});

/** An application just taken brings its own supply and motor a moment later: the path is asked
 *  of those, not of the figures that stood before them. */
function ownAwaited(): boolean {
  const device = underTest();
  return ui.firstApp !== "" && ui.firstApp === device && res.suggestion?.id !== device;
}

/** The power path for the inputs as they stand, and the step drawn again when it comes. */
export function pathNow(): PathView | null {
  const now = asked();
  if (!now) return null;
  if (ownAwaited() || linkAwaited(true)) return { answer: null, asking: true, fault: null };
  const was = res.path;
  if (motionAwaited() && !now.key.includes('"drawn":')) {
    const before = was && sameLine(was.key, now.key) && !was.fault ? was.answer : null;
    return { answer: before, asking: true, fault: null };
  }
  // An answer that could not be had is not kept as one: it is asked again on a later drawing.
  const retry = was?.fault && Date.now() - was.fault.at > RETRY_MS;
  if (was?.key === now.key && !retry) return viewOf(was);
  return ask(now, was);
}

/** Ask the path for a new question, the answer to the last one on the same line kept in view. */
function ask(now: { key: string; body: unknown }, was: typeof res.path): PathView {
  const before = was && sameLine(was.key, now.key) ? was.answer : null;
  if (!before) kept.path = null;
  res.path = { key: now.key, answer: before, asking: true, fault: null };
  const key = now.key;
  sent = key;
  let got: PathAnswer | Promise<PathAnswer>;
  try {
    got = askPath(now.body);
  } catch (e) {
    got = Promise.reject(e instanceof Error ? e : new Error(String(e)));
  }
  if (!(got instanceof Promise)) {
    // Answered at once: taken as it is, with nothing to draw again.
    res.path = { key, answer: got, asking: false, fault: null };
    kept.path = got;
    return viewOf(res.path);
  }
  void got.then(
    (answer) => landed(key, answer),
    (e: unknown) => {
      if (e instanceof Refused && !(e instanceof NotWorkedOut)) landed(key, e);
      else unreached(key, e);
    },
  );
  return viewOf(res.path);
}

function redraw(): void {
  if (app.state.step === DESIGN || app.state.step === RESULTS) draw.panel(true);
  // The chips under the drawing say what the doors say: drawn again with them (D401).
  if (app.state.step === DESIGN || app.state.step === RESULTS) draw.stage();
  // The rail's bar says the verdict too: it waited for the path with the rest.
  draw.rail();
}

function landed(key: string, answer: PathAnswer | Refused): void {
  if (sent !== key) return;
  res.path = { key, answer, asking: false, fault: null };
  if (!(answer instanceof Refused)) kept.path = answer;
  redraw();
}

/** No answer came: the design is not refused, and the path is asked again later. */
function unreached(key: string, e: unknown): void {
  if (sent !== key || !res.path) return;
  const said = e instanceof Error && e.message ? e.message : "the engine did not answer";
  // The answer kept from before was another question's: it is not judged as this one's.
  res.path = { ...res.path, answer: null, asking: false, fault: { at: Date.now(), said } };
  redraw();
}

/** Nothing of the path before is kept: a whole new state is put in place. */
export function forgetPath(): void {
  res.path = null;
  kept.path = null;
  sent = "";
  keepDrawn(null);
}

/** Open or shut the DC link's block on the line. */
export function toggleLink(): void {
  ui.linkOpen = !ui.linkOpen;
  draw.panel(true);
  document.querySelector<HTMLElement>("[data-path-link]")?.focus();
}

/** A rail of the control supplies made another way: the user's own from then on, the proposed way
 *  taking it back, and the path asked again. */
export function setRailWay(el: HTMLElement): void {
  const rail = el.dataset.railOf;
  const way = el.dataset.railWay;
  if (!rail || !way) return;
  const next = { ...app.state.railWays };
  if (el.dataset.railProposed === "1") delete next[rail];
  else next[rail] = way;
  if (JSON.stringify(next) === JSON.stringify(app.state.railWays)) return;
  const back = choicesNow();
  app.state.railWays = next;
  noteMoved(`${el.dataset.railName ?? "The rail"} as ${el.dataset.wayName ?? "chosen"}`, back);
  ui.unsaved = !save(app.state);
  draw.panel(true);
  document.querySelector<HTMLElement>(`[data-rail-of="${rail}"][data-rail-way="${way}"]`)?.focus();
}

type Choices = Moved["back"];
const choicesNow = (): Choices => ({
  railWays: { ...app.state.railWays },
  kind: app.state.link.kind,
  front: app.state.conditions.front_end,
  khz: app.state.conditions.fe_f_khz,
  fKhz: app.state.conditions.f_khz,
});
/** The path as it is asked now, as one string: what a line about a change belongs to. Anything
 *  else changed since (a voltage, a part, another design) and the line is no longer shown. */
export const choicesKey = (): string => asked()?.key ?? "";

/** A choice was made: what it was, the answer before it and the choices to go back to. */
function noteMoved(what: string, back: Choices): void {
  const view = pathNow();
  const before = view?.answer && !(view.answer instanceof Refused) ? view.answer : kept.path;
  ui.moved = { what, now: choicesKey(), before, back };
}

/** A figure entered at a part's set-up on the line: what it was, and the inputs as they stood. */
export function noteEntry(what: string, was: Entered): void {
  noteMoved(what, { ...choicesNow(), entry: was });
}

/** The last choice on the path taken back, in one press. */
export function undoMoved(): void {
  const m = ui.moved;
  if (!m || m.now !== choicesKey()) return;
  app.state.railWays = { ...m.back.railWays };
  app.state.link = { ...app.state.link, kind: m.back.kind };
  app.state.conditions.front_end = m.back.front;
  app.state.conditions.fe_f_khz = m.back.khz;
  app.state.conditions.f_khz = m.back.fKhz;
  // An entry at a part's set-up: the inputs it changed, as they stood, whose they were with them.
  if (m.back.entry) Object.assign(app.state, structuredClone(m.back.entry));
  ui.moved = null;
  ui.unsaved = !save(app.state);
  draw.panel(true);
  document.querySelector<HTMLElement>("#panel h2")?.focus();
}

/** The front end made with another circuit. A point on the chart presses its radio; the radio
 *  changes the design as on any step, and what it moved is noted once it has. */
export function setFrontWay(el: HTMLElement): void {
  const way = el.dataset.frontWay;
  if (!way || app.state.conditions.front_end === way) return;
  if (!(el instanceof HTMLInputElement)) {
    document.querySelector<HTMLInputElement>(`#panel input[name="front-end"][value="${way}"]`)?.click();
    return;
  }
  const back = choicesNow();
  const what = `The front end as ${el.dataset.wayName ?? "chosen"}`;
  setTimeout(() => {
    if (app.state.conditions.front_end !== way) return;
    noteMoved(what, back);
    draw.panel(true);
  });
}

/** The front end switched at another frequency, from its point on the chart. */
export function setFrontKhz(el: HTMLElement): void {
  const khz = el.dataset.frontKhz;
  if (!khz || app.state.conditions.fe_f_khz === khz) return;
  const back = choicesNow();
  app.state.conditions.fe_f_khz = khz;
  noteMoved(el.dataset.wayName ?? "The front end's frequency", back);
  ui.unsaved = !save(app.state);
  draw.panel(true);
}

/** The inverter switched at another frequency, from its point on the chart. */
export function setInverterKhz(el: HTMLElement): void {
  takeInverterKhz(Number(el.dataset.invKhz));
}

/** The inverter switched at `khz`, with one Undo: from the chart, or a finding's fix in the lab. */
export function takeInverterKhz(khz: number): void {
  if (!(khz > 0) || app.state.conditions.f_khz === khz) return;
  const back = choicesNow();
  app.state.conditions.f_khz = khz;
  noteMoved(`The inverter at ${khz} kHz`, back);
  ui.unsaved = !save(app.state);
  draw.panel(true);
}

/** The link's capacitors taken of another kind: the user's own from then on, the proposed kind
 *  taking it back, and the path asked again. */
export function setLinkKind(el: HTMLElement): void {
  const kind = el.dataset.linkKind;
  if (!kind) return;
  const to = el.dataset.linkProposed === "1" ? "" : kind;
  if (app.state.link.kind === to) return;
  const back = choicesNow();
  app.state.link = { ...app.state.link, kind: to };
  noteMoved(`The link's capacitors as ${el.dataset.wayName ?? "chosen"}`, back);
  ui.unsaved = !save(app.state);
  draw.panel(true);
  document.querySelector<HTMLElement>(`[data-link-kind="${kind}"]`)?.focus();
}

/** One of the link's parts set on or off: the user's own from then on, and the path asked again. */
export function setLinkPart(el: HTMLElement): void {
  const part = el.dataset.linkPart as LinkPart;
  const to = el.dataset.linkSet;
  if (!LINK_PARTS.includes(part) || (to !== "on" && to !== "off")) return;
  if (app.state.link[part] === to && el instanceof HTMLInputElement) return;
  app.state.link = { ...app.state.link, [part]: to };
  ui.unsaved = !save(app.state);
  draw.panel(true);
  document.querySelector<HTMLElement>(`[data-link-part="${part}"][data-link-set="${to}"]`)?.focus();
}
