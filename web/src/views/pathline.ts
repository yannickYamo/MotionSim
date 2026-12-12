// The power path drawn as a line: the drive as a run of blocks from its source to its motor,
// joined by one bus. On the path's own step every block is a door into its part's set-up,
// opened under it in any order, with its state once the path is worked out, and the control
// closes the run; on the answer each block carries its mark.

import { frontEndNow } from "../actions/frontend";
import { Refused } from "../api";
import type { PathStage } from "../api";
import { eng, escape, sentence } from "../format";
import { icon } from "../icons";
import { app, underTest } from "../store";
import { STATE_ICON } from "../verdictwords";
import type { PartState } from "./doorsetup";

/** A figure as a box would take it: three significant figures, no trailing zeros. */
export const short = (v: number): string => String(Number(v.toPrecision(3)));

/** Each stage's symbol, drawn as the plate draws: 1.4 strokes in the current ink, round ends. */
const SYMBOL: Record<string, string> = {
  mains: '<circle cx="12" cy="12" r="7.5"/><path d="M7.5 12c1.5-3 3-3 4.5 0s3 3 4.5 0"/>',
  battery: '<path d="M3 12h6M15 12h6M9 6v12M15 9v6"/>',
  // An array in the sun.
  solar:
    '<circle cx="12" cy="12" r="4"/><path d="M12 3v2.5M12 18.5V21M3 12h2.5M18.5 12H21M5.6 5.6l1.8 1.8M16.6 16.6l1.8 ' +
    '1.8M5.6 18.4l1.8-1.8M16.6 7.4l1.8-1.8"/>',
  supply: '<circle cx="12" cy="12" r="7.5"/><path d="M12 6.5v4M10 8.5h4M10 15.5h4"/>',
  front_end: '<path d="M3 12h6M15 12h6M9 7l6 5-6 5zM15 7v10"/>',
  link: '<path d="M3 12h7M14 12h7M10 6v12M14 6v12"/>',
  aux: '<rect x="5" y="6" width="14" height="12" rx="1"/><path d="M8 10h3M8 14h8M15 9v2"/>',
  inverter:
    '<rect x="4" y="5" width="16" height="14" rx="1"/>' +
    '<path d="M4 19L20 5M6.5 9h4M13.5 15c.8-1.3 1.7-1.3 2.5 0s1.7 1.3 2.5 0"/>',
  motor: '<circle cx="12" cy="12" r="7.5"/><path d="M9 15V9l3 4 3-4v6"/>',
  // The control: a loop around the plant, its sensor fed back.
  control: '<rect x="6" y="5" width="12" height="8" rx="1"/><path d="M3 9h3M18 9h3v10H3V9M9 9h1.5l1-2 1 4 1-2H15"/>',
  // A DC-DC stage: the converter's square parted by its diagonal, = in and = out.
  dcdc:
    '<rect x="4" y="5" width="16" height="14" rx="1"/>' +
    '<path d="M4 19L20 5M6.5 8.5h4M6.5 10.5h4M13.5 14h4M13.5 16h4"/>',
  // An AC-to-DC stage: ~ in, = out.
  charger:
    '<rect x="4" y="5" width="16" height="14" rx="1"/>' +
    '<path d="M4 19L20 5M6.5 10c.8-1.3 1.7-1.3 2.5 0s1.7 1.3 2.5 0M13.5 14h4M13.5 16h4"/>',
  // AC outlets: a socket with its sine.
  outlet: '<circle cx="12" cy="12" r="7.5"/><path d="M7.5 12c1.5-3 3-3 4.5 0s3 3 4.5 0"/><path d="M12 19.5V22"/>',
  // A resistor on the bus.
  resistor: '<path d="M3 12h4l1.5-3 3 6 3-6 3 6 1.5-3h2"/>',
};

export const symbol = (id: string): string =>
  `<svg class="path-symbol" viewBox="0 0 24 24" aria-hidden="true"><g fill="none" stroke="currentColor" ` +
  `stroke-width="1.4" stroke-linecap="round" stroke-linejoin="round">${SYMBOL[id] ?? SYMBOL.link}</g></svg>`;

/** The supply's few words where the engine has not said them yet. */
const SOURCE_WORDS: Record<string, string> = { mains: "Mains", battery: "Battery", "one-way": "DC supply" };

/** The stages as the design stands, before the engine has answered: the same run of blocks. */
export function stagesNow(): PathStage[] {
  const { state } = app;
  const kind = state.supply === "mains" ? "mains" : state.supply === "battery" ? "battery" : "supply";
  return [
    { id: "source", name: "Source", kind },
    ...(state.supply === "mains" ? [{ id: "front_end" as const, name: "Front end" }] : []),
    { id: "link", name: "DC link" },
    { id: "inverter", name: "Inverter", part: underTest() },
    { id: "motor", name: "Motor" },
  ];
}

/** The source in a few words: as the engine said it, else from the supply as it stands. */
function sourceClass(s: PathStage): string {
  if (s.said) return sentence(s.said);
  const { state } = app;
  const c = state.conditions;
  return state.supply === "mains" ? `${c.mains_v} V mains` : `${short(c.v_dc)} V ${SOURCE_WORDS[state.supply]}`;
}

/** The front end's circuit: the one on the path, else the one chosen or proposed for the mains. */
function frontClass(s: PathStage): string {
  if (s.name_of) return s.name_of;
  const fe = frontEndNow();
  return fe && fe !== "asking" && !(fe instanceof Refused) ? fe.result.name : "Proposed for the mains";
}

/** The control supplies in a few words: the converter from the bus, and how the high sides are
    driven. The engine's sentence says why; it is too long for a block on the line. */
function auxClass(s: PathStage): string {
  const from = s.rails?.[0]?.kind;
  const converter = from === "flyback" ? "Flyback" : from === "buck" ? "Buck" : "";
  const gate = s.gate === "isolated" ? "isolated bias" : s.gate === "bootstrap" ? "bootstrap" : "";
  return [converter, gate].filter(Boolean).join(" · ");
}

/** What a stage is built with, in a few words under its name: once there is something to say. */
function classOf(s: PathStage): string {
  const { state, setup } = app;
  if (s.id === "source") return sourceClass(s);
  if (s.id === "front_end") return frontClass(s);
  if (s.id === "link") return s.capacitance ? eng(s.capacitance, "F", 2) : "Capacitors and their parts";
  if (s.id === "aux") return auxClass(s);
  if (s.id === "inverter") return setup.devices.find((d) => d.id === s.part)?.name ?? "No part yet";
  return setup.motors[state.kind]?.label ?? "";
}

/** The state of a stage, in the one vocabulary: on the answer only, never on the path's own step. */
const LEVEL_WORD: Record<string, [keyof typeof STATE_ICON, string]> = {
  ok: ["ok", "Passes"],
  caution: ["caution", "Needs a change"],
  undecided: ["undecided", "Undecided"],
  fail: ["fail", "Ruled out"],
};

const stageMark = (s: PathStage): string => levelMark(s.level);

/** A stage's mark on the answer: its icon and its word in the one vocabulary. */
export function levelMark(level: string | undefined): string {
  const said = level ? LEVEL_WORD[level] : undefined;
  if (!said) return "";
  const [tone, word] = said;
  return `<span class="path-level ${tone}">${icon(STATE_ICON[tone])}${word}</span>`;
}

/** How a line is drawn: on the path's own step (false), on the answer with each block's mark
 *  (true), or on the answer while it is worked out, each mark's place held empty. */
export type Marked = boolean | "awaited";

/** A mark's place while the answer is worked out: its room, and nothing said. */
const AWAITED = `<span class="path-level awaited" aria-hidden="true">${icon("circle-check")}&nbsp;</span>`;

/** One block of the line on the answer: its mark, or its place held while the answer is
 *  worked out. */
function block(s: PathStage, marked: Marked): string {
  const kind = s.id === "source" ? (s.kind ?? "supply") : s.id;
  const inner =
    `<span class="path-mark">${symbol(kind)}</span>` +
    `<span class="path-name">${escape(s.name)}</span>` +
    `<span class="path-class">${escape(classOf(s))}</span>` +
    (marked === true ? stageMark(s) : marked ? AWAITED : "");
  return `<li class="path-stage" data-path-stage="${s.id}" tabindex="-1">${inner}</li>`;
}

/** What the path step gives its line: for each part, whether its set-up is open, what it
 *  opens, and its state; and the control's block, which opens the lab. */
export interface Doors {
  open: (id: string) => boolean;
  body: (s: PathStage) => string;
  state: (s: PathStage) => PartState | null;
  /** The control: the scheme it runs, in a few words. */
  control: string;
  /** What stands under a part's block, outside its press: the supplies' rails. */
  after?: (s: PathStage) => string;
  /** A part whose state is still to come: its line is held, so the line does not grow when it does. */
  held?: (s: PathStage) => boolean;
}

/** A state's place while it is worked out: its room, and nothing said. */
const HELD_STATE =
  `<span class="door-state is-held" aria-hidden="true"><span class="door-word">&nbsp;</span>` +
  `<span class="door-why">&nbsp;</span></span>`;

/** A part's state on its block: the word with its icon, and why. Never colour alone. */
function stateSaid(st: PartState | null): string {
  if (!st) return "";
  return (
    `<span class="door-state"><span class="door-word">${icon(STATE_ICON[st.tone])}${escape(st.word)}</span>` +
    `${st.why ? `<span class="door-why">${escape(st.why)}</span>` : ""}</span>`
  );
}

/** A part's state, or its place held while it is worked out. */
const stateOrHeld = (st: PartState | null, held: boolean): string => (st ? stateSaid(st) : held ? HELD_STATE : "");

/** The press of a part's block: the link's keeps its own hook, the others are doors. */
function pressAttrs(id: string, open: boolean): string {
  const hook = id === "link" ? "data-path-link" : `data-door="${id}"`;
  const region = id === "link" ? "link-parts" : `door-${id}`;
  return `${hook} aria-expanded="${open}"${open ? ` aria-controls="${region}"` : ""}`;
}

/** One block of the line on the path's step: a door into the part's set-up, opened under it. */
function doorBlock(s: PathStage, d: Doors): string {
  const kind = s.id === "source" ? (s.kind ?? "supply") : s.id;
  const open = d.open(s.id);
  const st = d.state(s);
  const body = open ? d.body(s) : "";
  const go = `<span class="path-open">${open ? "Close" : "Set up"}${icon("chevron-down")}</span>`;
  const inner =
    `<span class="path-mark">${symbol(kind)}</span>` +
    `<span class="door-text"><span class="path-name">${escape(s.name)}</span>` +
    `<span class="path-class">${escape(classOf(s)) || "&nbsp;"}</span></span>${go}` +
    stateOrHeld(st, d.held?.(s) ?? false);
  const region =
    body && s.id !== "link"
      ? `<div class="door-body" id="door-${s.id}" role="group" aria-label="${escape(s.name)}: its set-up">${body}</div>`
      : body && `<div class="door-body">${body}</div>`;
  const tone = st ? ` tone-${st.tone}` : "";
  return (
    `<li class="path-stage door${tone}${open ? " is-open" : ""}" data-path-stage="${s.id}">` +
    `<button type="button" class="path-press" ${pressAttrs(s.id, open)}>${inner}</button>` +
    `${d.after?.(s) ?? ""}${region}</li>`
  );
}

/** The control's block, after the motor: it runs the stage, and opens the control lab. */
const controlBlock = (said: string): string =>
  `<li class="path-stage door is-control" data-path-stage="control">` +
  `<button type="button" class="path-press" data-door="control">` +
  `<span class="path-mark">${symbol("control")}</span>` +
  `<span class="door-text"><span class="path-name">Control</span>` +
  `<span class="path-class">${escape(said)}</span></span>` +
  `<span class="path-open">Open the lab${icon("arrow-right")}</span></button></li>`;

/** The line: the stages from the source to the shaft, joined by one bus. */
export function pathLine(stages: PathStage[], marked: Marked = false, doors?: Doors): string {
  if (marked || !doors)
    return (
      `<ol class="path-line${marked ? " is-marked" : ""}" aria-label="Power path, from the source to the motor">` +
      `${stages.map((s) => block(s, marked)).join("")}</ol>`
    );
  return (
    `<ol class="path-line is-doors" aria-label="Power path, from the source to the motor: press a part to set it up">` +
    `${stages.map((s) => doorBlock(s, doors)).join("")}${controlBlock(doors.control)}</ol>`
  );
}
