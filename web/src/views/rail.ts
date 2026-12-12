// The steps down the side, and the bar at the foot of each step that leads to the next.

import { icon } from "../icons";
import { modifyOnStep, modifying } from "../actions/blockacts";
import { modifyDone, modifyHead } from "./modifyhead";
import { setupOf } from "./doorsetup";
import { DESIGN, DEVICE, DUTY, NEXT_WORDS, RESULTS, SETUPS, STATIONS, SUPPLY } from "../steps";
import { degrees, escape, watts } from "../format";
import { unusedEntries } from "../boxes";
import { app, blockedStep, conditionsGiven, focused, pending, res, shownMadeUp } from "../store";
import { put } from "./morph";
import { $ } from "./html";
import { verdictToken } from "../verdictwords";
import { pathRefusal } from "./pathanswer";
import { verdictFinal, wordsOf } from "./verdictline";
import { controlStatus } from "../control/entry";
import type { LabState } from "../control/entry";
import { held, unitDutyNames, unitOn } from "../unit/journey";
import { unitSaid } from "../unit/answer";

/** The unit has no part to bring and no drive to refuse: a step is opened or not. */
const stepState = (k: number): string =>
  unitOn() ? (k !== app.state.step && app.state.visited.includes(k) ? "done" : "todo") : driveStep(k);

function driveStep(k: number): string {
  const { state } = app;
  if (k === blockedStep()) return "blocked";
  // A step with an entry that was not used is not done: the figure before it is in use.
  if (unusedEntries().some((x) => x.step === k)) return "unused";
  if (k === DEVICE && state.reached > DEVICE && !state.devices.length) return "blocked";
  const none = !pending() && res.proposal && !res.proposal.candidates.some((c) => c.result);
  if (k === RESULTS && state.reached >= RESULTS && none) return "blocked";
  // Three states: the step open now, a step opened before, and one not opened yet. A step
  // passed over on the way to the results is not opened, and is never ticked.
  return k !== state.step && state.visited.includes(k) ? "done" : "todo";
}

/** The step open now waits on the user before anything can be worked out: no part chosen
 *  yet, or a figure the cooling needs. Only then is the station marked as the next action. */
function needsAction(k: number): boolean {
  if (unitOn()) return false;
  if (k === DEVICE) return !app.state.devices.length;
  return k === SUPPLY && !!res.waiting;
}

/** A step's state, said for a screen reader. */
function saidOf(st: string, current: boolean): string {
  if (st === "blocked") return "needs a change";
  if (st === "unused") return "an entry was not used";
  if (current) return "current step";
  return st === "done" ? "opened before" : "not opened yet";
}

/** The mark in a step's station. */
function glyphOf(st: string, current: boolean, own: string): string {
  if (st === "blocked" || st === "unused") return icon("alert-triangle");
  return icon(st === "done" && !current ? "check" : own);
}

/** The line under a station's name. */
function aboutOf(st: string, panels: readonly number[], own: string): string {
  if (st === "blocked")
    return panels.includes(DEVICE) && !app.state.devices.length ? "Choose a part" : "Needs a change";
  return st === "unused" ? "An entry was not used" : own;
}

/** A station's state, from its panels' own: blocked or unused where any of them is, done once
 *  every one of them was opened and none is open now. */
function stationState(panels: readonly number[], current: boolean): string {
  const states = panels.map(stepState);
  if (states.includes("blocked")) return "blocked";
  if (states.includes("unused")) return "unused";
  // The duty is one station walked through any of its panels: its switch moves among them, and the
  // answer is one press from each, so opening one of them is having been there.
  return !current && panels.some((k) => app.state.visited.includes(k)) ? "done" : "todo";
}

/** One station of the rail: its mark, its name, and its state said for a screen reader. Pressed,
 *  it opens its first panel: from a block's full set-up, "The design" goes back to the board. */
/** Each station's name as a phone's row of steps shows it under its mark: words of its full name,
 *  so what is read aloud and what is seen agree. */
const SHORT = ["Application", "Must do", "Design", "Answer"];

function station(s: (typeof STATIONS)[number], n: number): string {
  const panels = s.panels as readonly number[];
  const current = panels.includes(app.state.step);
  const st = stationState(panels, current);
  const k = panels[0];
  const mark = `<span class="station">${glyphOf(st, current, s.icon)}</span>`;
  const text =
    `<span class="step-text"><span class="step-name"><span class="step-number">${n + 1}</span>${s.name}</span>` +
    `<span class="step-about">${aboutOf(st, panels, s.about)}</span></span>`;
  const button =
    `<button type="button" data-step="${k}" data-station="${n}" aria-describedby="station-${n}-state" ` +
    `title="${s.name}" ${current ? 'aria-current="step"' : ""}>${mark}${text}` +
    `<span class="step-short">${SHORT[n]}</span></button>`;
  const said = `<span class="sr" id="station-${n}-state">${saidOf(st, current)}</span>`;
  const cls = st === "unused" ? "blocked unused" : st;
  const marked = current && needsAction(app.state.step) ? " needs-action" : "";
  return `<li class="${cls}${current ? " is-current" : ""}${marked}">${button}${said}</li>`;
}

/** What the control lab's panel says of where it stands, and what a press does from there. */
const LAB_WORDS: Record<LabState, [string, string]> = {
  local: ["Runs on your computer", "runs on your computer: pressed, it shows the one command that starts it"],
  "no-part": ["Needs a part first", "needs a part first: pressed, it leads to the parts"],
  waiting: ["Press to open", "pressed, it opens over the answer, once the scheme for this design is chosen there"],
  choosing: ["Choosing…", "choosing a scheme for this design; pressed, it opens once one is chosen"],
  unreachable: ["Not available now", "not available now: the answer says why"],
  ready: ["Ready", "ready: opens the control lab"],
};

/** The control lab, under the five steps and set apart from them by a rule: a project of its
 *  own on the same design, so not numbered and not a station of the route. It says where it
 *  stands (greyed until there is a part to control) and opens the lab, or leads to it. */
function labPanel(): string {
  const { state, scheme } = controlStatus();
  const [word, said] = LAB_WORDS[state];
  // The panel says only where it stands; the scheme it is ready on is in its tooltip and its
  // description for a screen reader, never in a visible line that runs long. Where the rail is
  // narrow its mark keeps one visible word, "Lab", as each step keeps its name.
  const on = state === "ready" && scheme ? escape(scheme) : "";
  const title = on ? `Control lab: ${on}` : "Control lab";
  const button =
    `<button type="button" class="lab-entry" data-control-rail data-state="${state}" ` +
    `aria-describedby="lab-entry-said" title="${title}">` +
    `<span class="lab-entry-mark">${icon("route")}</span>` +
    `<span class="lab-entry-text"><span class="lab-entry-name">Control lab` +
    `<span class="lab-entry-go" aria-hidden="true">${icon("arrow-right")}</span></span>` +
    `<span class="lab-entry-state">${word}</span></span><span class="step-short">Lab</span></button>`;
  const sr = `<span class="sr" id="lab-entry-said">${said}${on ? ` on ${on}` : ""}</span>`;
  const cls = `rail-lab${state === "ready" ? " is-ready" : ""}${state === "no-part" ? " is-idle" : ""}`;
  return `<div class="${cls}">${button}${sr}</div>`;
}

/** The page's one h1 names the step as well as the product, for a screen reader's list of headings
 *  and the browser's tab; the step's own heading under it stays as it is drawn. */
export function named(step: string): void {
  const spot = document.querySelector("[data-step-name]");
  if (spot) spot.textContent = `: ${step}`;
  document.title = `${step} · MotionSim`;
}

export function renderRail(): void {
  put($("#rail"), `<ol>${STATIONS.map(station).join("")}</ol>${labPanel()}`);
}

/** What the figures say now, in a few words, for the bar at the foot of a phone's screen,
 *  where the drawing and its readouts are out of sight above the form. Shown on a phone only,
 *  and kept from screen readers: the readouts say the same. */
export function barStatus(): string {
  if (unitOn()) {
    if (app.state.step !== RESULTS) return "";
    const said = unitSaid();
    return said ? verdictToken(said) : held.asking ? "Working…" : "";
  }
  if (!app.state.devices.length || !conditionsGiven()) return "";
  if (pending()) return "Working…";
  const c = focused();
  const r = c?.result;
  if (!c || !r || res.fault || res.blocked) return "";
  // A word is said once it is final: the motion followed and the power path worked out.
  if (!verdictFinal(c)) return pathRefusal(c) ? "" : "Working…";
  return `${verdictToken(wordsOf(c))} · ${degrees(r.tj_peak)} · ${watts(r.loss)}`;
}

/** The same words as the bar sets them, on a phone's one row: a figure stays with its unit and
 *  a dot with the words before it, so the line turns only between two of its parts. */
export const barWords = (): string => barStatus().replace(/ · /g, "\u00a0· ").replace(/(\d) /g, "$1\u00a0");

/** Say the figures again in the bar, where it is on the page. */
export function renderBarStatus(): void {
  const el = document.querySelector<HTMLElement>("#panel .bar-status");
  if (el) el.textContent = barWords();
}

/** At the top of a block's full set-up: the way back to the design, and on the duty's three
 *  panels the switch between them, the one open marked in ink. Nothing on the other panels. */
export function dutySwitch(): string {
  const at = app.state.step;
  if (!SETUPS.includes(at)) return "";
  // Under Modify: its one header, Done the way out.
  if (modifyOnStep()) return modifyHead();
  const back =
    `<p class="setup-back"><button type="button" class="link" data-step="${DESIGN}">${icon("arrow-left")}` +
    `The design</button><span class="quiet small">Its full set-up</span></p>`;
  if (!DUTY.some(([k]) => k === at)) return back;
  const press = ([k, name]: [number, string]) =>
    `<button type="button" data-duty="${k}" class="${k === at ? "is-on" : ""}"` +
    `${k === at ? ' aria-current="true"' : ""}>${name}</button>`;
  const names = unitOn() ? unitDutyNames() : DUTY;
  return `${back}<nav class="segmented duty-switch" aria-label="Duty">${names.map(press).join("")}</nav>`;
}

/** Under Modify, the panel's end: after the step's comparison of parts the switch's own figures
 *  (its switching frequency and how many share a switch), then Done, the one way out, where every
 *  step's way on stands. */
export function modifyTail(): string {
  const m = modifying.block;
  if (!m) return "";
  const figures = modifyOnStep() && m === "switch" ? setupOf({ id: "inverter", name: "Inverter" }, "") : "";
  const own = figures
    ? `<section class="modify-figures" aria-label="Its figures"><h3>Its figures</h3>${figures}</section>`
    : "";
  return `${own}${modifyDone()}`;
}

/** Why the way on from step k cannot be taken yet, with the id it is said under; null where it can. */
function holdBack(k: number): { id: string; said: string; next: boolean } | null {
  if (unitOn()) return null;
  if (k === DEVICE && !app.state.devices.length && !shownMadeUp())
    return { id: "need-device", said: "Bring a part, or try a made-up one, to go on.", next: true };
  // With no answer from the engine there are no results to see: the way to them waits for it.
  if (res.fault && ON_TO_ANSWER.includes(k))
    return { id: "need-answer", said: "Not worked out yet: see the note at the top of this step.", next: true };
  return null;
}

/** Back one station; from a block's full set-up, back to the design it was opened from. */
function backButton(k: number): string {
  if (k <= 0) return "<span></span>";
  const setup = SETUPS.includes(k);
  const words = setup ? "The design" : "Back";
  const to = setup ? DESIGN : k - 1;
  return `<button type="button" class="ghost" data-step="${to}">${icon("arrow-left")}${words}</button>`;
}

/** The design and its blocks' full set-ups: each leads straight to the answer. */
const ON_TO_ANSWER = [DESIGN, ...SETUPS];

/** The press to the next step: from the design or any of its set-ups, the answer. */
function stepOn(k: number, off: string): string {
  const face = `${NEXT_WORDS[k]}${icon("arrow-right")}`;
  const to = ON_TO_ANSWER.includes(k) ? RESULTS : k + 1;
  return `<button type="button" class="primary" data-go data-step="${to}" ${off}>${face}</button>`;
}

/** What a held press carries: disabled, and described by the line saying why. */
const offOf = (held: { id: string } | null | undefined): string =>
  held ? `disabled aria-describedby="${held.id}${held.id === "need-answer" ? " fault" : ""}"` : "";

export function nextButton(k: number): string {
  // Under Modify, Done is the one way out: it takes the way on's place at the panel's foot
  // (modifyTail, drawn last, after the block's own figures).
  if (modifying.block) return "";
  const back = backButton(k);
  // Every part, made-up or the user's own, is walked through the steps in turn: the results
  // are reached from the load's step, never from the part's.
  const held = holdBack(k);
  const next = stepOn(k, held?.next ? offOf(held) : "");
  // A way on that cannot be taken says why beside it, in the bar itself: never only to a screen reader.
  const why = held ? `<p class="need" id="${held.id}">${held.said}</p>` : "";
  const status = k >= DESIGN && !why ? `<p class="bar-status" aria-hidden="true">${barWords()}</p>` : "";
  return `<div class="actions${why ? " has-need" : ""}">${status}${back}${why}${next}</div>`;
}
