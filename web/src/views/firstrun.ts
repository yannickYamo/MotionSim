// The first visit's screen: how to start, in three equal ways in, each saying its
// outcome before the press and, where a model is asked, that it uses the user's key. Choose an
// application (its tiles; its common practice once chosen, then what it must do), start from a part
// (dropped, typed in the compact symbol, value, unit table, or a made-up one; then the applications
// it suits ranked, views/partfirst.ts), or describe it (a draft from the chat, views/describe.ts).
// A part of one's own is also brought later, in the power switch's block on the design.

import { api } from "../api";
import { escape, sentence } from "../format";
import { practiceList } from "./practice";
import { landing } from "./landing";
import { icon } from "../icons";
import { app, ui } from "../store";
import type { TypedField } from "../typedkind";
import { fieldsOf, kindOf } from "../typedkind";
import type { DeviceSummary } from "../api";
import { dropZone, howToRead, lastOutcome, spareExamples } from "./device";
import { describeBody } from "./describe";
import { boardBody } from "./boardfirst";
import { oursList, partAlone, partFirstCard } from "./partfirst";
import { nextButton } from "./rail";
import { APPLICATION, DEVICE, NEXT_WORDS } from "../steps";
import { kindSwitch } from "./typed";
import { waiting } from "./html";
import { isUnitApp, shownUnit, unitOn } from "../unit/journey";
import { unitPractice, unitTiles } from "../unit/views";

/** Whether the first visit's own screens are open: the application's question, or the ways to
 *  bring your part on the parts step. No verdict is said on them. */
export const firstRunShown = (): boolean =>
  ui.firstRun &&
  !app.state.devices.length &&
  (app.state.step === APPLICATION || (app.state.step === DEVICE && ui.yourPart));

/** Whether the parts step shows the first visit's ways to bring your own part. */
export const yourPartShown = (): boolean => ui.yourPart && !app.state.devices.length;

/** An application's name as its made-up part says it. */
const useOf = (d: DeviceSummary): string => sentence(d.use ?? d.name.replace(/^made-up /, ""));

/** One application to choose: its icon over its name. */
function appTile(d: DeviceSummary): string {
  // The application in hand stays on the list, marked, so it can be chosen again.
  const on = app.state.application === d.id;
  return (
    `<button type="button" class="app-tile" data-first-app="${escape(d.id)}" aria-pressed="${on}">` +
    `<span class="app-mark">${icon(d.practice?.icon ?? "engine")}</span>` +
    `<span class="app-name">${escape(useOf(d))}</span></button>`
  );
}

/** The first screen's ways in, each with its outcome in one line. Where a model is asked, the
 *  way's own body says it uses the user's key, beside the press that asks. "Start from your board"
 *  is shown where a board can be read: on this machine's engine, not the browser's own. */
const WAYS: { way: typeof ui.way; mark: string; name: string; said: string }[] = [
  {
    way: "app",
    mark: "category",
    name: "Choose an application",
    said: "Its common practice, block by block.",
  },
  {
    way: "part",
    mark: "cpu",
    name: "Start from a part",
    said: "Your switch, ranked against what it suits.",
  },
  {
    way: "describe",
    mark: "message-circle",
    name: "Describe it",
    said: "In your words; we draft the figures.",
  },
  {
    way: "board",
    mark: "circuit-board",
    name: "Start from your board",
    said: "A KiCad or IPC-2581 file, block by block.",
  },
];

/** The ways in, as three equal presses: the one open pressed, its body under them. */
function waysIn(): string {
  const press = (w: (typeof WAYS)[number]) =>
    `<button type="button" class="way-in" data-way="${w.way}" aria-pressed="${ui.way === w.way}">` +
    `<span class="way-name">${icon(w.mark)}${escape(w.name)}</span>` +
    `<span class="way-said">${escape(w.said)}</span></button>`;
  const shown = WAYS.filter((w) => w.way !== "board" || api.mode() !== "browser");
  const four = shown.length === 4 ? " is-four" : "";
  return `<div class="ways-in${four}" role="group" aria-labelledby="ways-label">${shown.map(press).join("")}</div>`;
}

/** The applications to choose from, the first way's body. */
function appTiles(): string {
  // Every application, tried or not; a stage's own made-up part (STAGE_EXAMPLES) opens none.
  const made = app.setup.devices.filter((d) => d.example && !d.stage_part);
  const tiles = made.map(appTile).join("") + unitTiles();
  const cls = `app-tiles${landing("tiles")}`; // they rise in once a visit
  return `<div class="${cls}" role="group" aria-label="Applications">${tiles}</div>`;
}

/** Start from a part's body: the part brought ranked against the applications, else the ways to
 *  bring it (a file, its figures, or a made-up one). */
function partBody(): string {
  // What was read of a datasheet stays said above the ranking it leads to.
  if (partAlone()) return `${lastOutcome()}${partFirstCard()}`;
  // The drop first, then ours to press, then its figures typed: the order most people have them in.
  return `${yourPartBody()}${oursList(spareExamples().filter((d) => !d.stage_part))}${quickTable(false)}`;
}

const BODIES: Record<typeof ui.way, () => string> = {
  app: appTiles,
  part: partBody,
  describe: describeBody,
  board: boardBody,
};

/** Whether the first screen's own question (the ways in, nothing picked yet) is what the panel shows.
 *  On a phone the drawing then waits: there is nothing of the product to draw yet. */
export const askingShown = (): boolean =>
  firstRunShown() &&
  !ui.yourPart &&
  app.state.step === APPLICATION &&
  ui.way === "app" &&
  !shownApplication() &&
  !isUnitApp(ui.firstPick) &&
  !(unitOn() && !ui.firstPick && !ui.tiles);

/** The first screen: how to start, the three ways in, and the body of the one open. */
function question(): string {
  return (
    `<h2 tabindex="-1" class="first-title" id="ways-label">How do you start?</h2>` +
    `${waysIn()}<div class="way-body" data-way-body="${ui.way}">${BODIES[ui.way]()}</div>`
  );
}

/** Back from an application's common practice to the applications. */
export const APPLICATIONS_BACK =
  `<button type="button" class="ghost first-back" data-first-pick-back>` + `${icon("arrow-left")}Applications</button>`;

/** The application chosen: what its drives are usually built with, and the part to go on with. */
function practice(d: DeviceSummary, walking: boolean): string {
  const own = walking && d.id === app.state.application;
  // Back to the applications stands where Back stands on every step: left of the way on, at the foot.
  return (
    `${own ? APPLICATIONS_BACK : ""}<h2 tabindex="-1" class="first-title">${escape(useOf(d))}</h2>` +
    `<p class="lead">Common practice for this application.</p>` +
    `${practiceList(d.practice?.rows ?? [])}${own ? "" : goOn("data-first-use")}`
  );
}

/** The one way on from an application: to what it must do. A part of one's own is brought in the
 *  power switch's block, on the design. */
export const goOn = (press: string): string =>
  `<div class="actions first-go">${APPLICATIONS_BACK}<button type="button" class="primary" data-go ${press}>` +
  `${NEXT_WORDS[APPLICATION]}${icon("arrow-right")}</button></div>`;

/** Each figure's symbol as a datasheet prints it, with its subscript. */
const SYMBOL: Record<string, [string, string]> = {
  v_rated: ["V", "DS"],
  i_rated: ["I", "D"],
  tj_max: ["T", "j,max"],
  rth_jc: ["R", "th(j-c)"],
  rds_on: ["R", "DS(on)"],
  v_th: ["V", "GS(th)"],
  v_plateau: ["V", "plateau"],
  q_gs: ["Q", "gs"],
  q_gd: ["Q", "gd"],
  rth_jc_diode: ["R", "th(j-c),D"],
  vce_sat: ["V", "CE(sat)"],
  vce_current: ["I", "C"],
  v_ce0: ["V", "CE0"],
  vf: ["V", "F"],
  vf_current: ["I", "F"],
  v_f0: ["V", "F0"],
  e_on: ["E", "on"],
  e_off: ["E", "off"],
  e_rr: ["E", "rr"],
  e_current: ["I", "test"],
  e_voltage: ["V", "test"],
  hot_tj: ["T", "j,hot"],
};

/** An IGBT's own symbols where a MOSFET's would be wrong. */
const IGBT_SYMBOL: Record<string, [string, string]> = { v_rated: ["V", "CES"], i_rated: ["I", "C"] };

/** One row of the compact table: symbol, value, unit, and the figure's name in small print. */
function row(f: TypedField, igbt: boolean): string {
  const id = `t-${f.key}`;
  const [base, sub] = (igbt && IGBT_SYMBOL[f.key]) || SYMBOL[f.key] || [f.label, ""];
  const wrong = ui.typedWrong[f.key];
  const note = !wrong ? ui.typedNotes[f.key] : "";
  const said = wrong
    ? `<span class="q-said said-wrong" id="${id}-w">${escape(wrong)}</span>`
    : note
      ? `<span class="q-said" id="${id}-c">${escape(note)}</span>`
      : "";
  const assumed = f.required ? "" : `<span class="q-assumed">assumed if empty</span>`;
  const value = escape(app.state.typed[f.key] ?? "");
  const input =
    `<input id="${id}" data-typed="${f.key}" autocomplete="off" spellcheck="false" value="${value}" ` +
    `aria-label="${escape(f.label)}, ${escape(f.unit)}"${wrong ? ' aria-invalid="true"' : ""}` +
    `${said ? ` aria-describedby="${id}-${wrong ? "w" : "c"}"` : ""}/>`;
  return (
    `<tr${wrong ? ' class="is-wrong"' : ""}><th scope="row">` +
    `<span class="sym">${escape(base)}<sub>${escape(sub)}</sub></span>` +
    `<span class="q-name">${escape(f.label)}${assumed}</span></th>` +
    `<td class="q-value">${input}</td><td class="q-unit">${escape(f.unit)}</td>` +
    `<td class="q-note">${said}</td></tr>`
  );
}

/** The figures a verdict needs, as a table to type or paste into; the rest is assumed. */
function quickTable(back = true): string {
  const form = app.setup.typed;
  const kind = kindOf(app.state.typed, form);
  const fields = fieldsOf(kind, form);
  const main = fields.filter((f) => f.required || f.main);
  const rest = fields.length - main.length;
  const paste =
    `<label class="paste" for="paste-row">${icon("clipboard")}` +
    `<span>Paste a datasheet row or table</span></label>` +
    `<textarea id="paste-row" data-paste rows="2" spellcheck="false" ` +
    `placeholder="VDS 100 V   RDS(on) 4.5 5.8 mΩ   Qgd 12 nC   RthJC 0.9 K/W">${escape(ui.pasted)}</textarea>`;
  const table =
    `<table class="quick"><caption class="sr">The figures of your part</caption><tbody>` +
    `${main.map((f) => row(f, kind === "igbt")).join("")}</tbody></table>`;
  const busy = ui.typedBusy;
  const count = Object.keys(ui.typedWrong).length;
  const wrong = count
    ? `<p class="help said-wrong" role="alert">` +
      `${count === 1 ? "One figure needs" : `${count} figures need`} a change.</p>`
    : "";
  // The engine's refusal, unless a row of the table says it at its box.
  const atBox = main.some((f) => f.key === ui.typedRefused?.field && ui.typedWrong[f.key]);
  const refused =
    ui.typedRefused && !atBox
      ? `<p class="help said-wrong" role="alert">${escape(sentence(ui.typedRefused.reason))}.</p>`
      : "";
  const go =
    `<button type="button" class="primary" data-go data-quick-add ${busy ? 'disabled aria-busy="true"' : ""}>` +
    `${busy ? "Building the part" : "Add this part"}${icon("arrow-right")}</button>`;
  const assumed =
    `<p class="quiet small">${rest} more figures, the motor, the point and the load: ` +
    `assumed, each said with the verdict.</p>`;
  return (
    `<section class="path quick-path"><h3>Or its figures</h3>${paste}${kindSwitch(kind)}${table}${assumed}` +
    `${wrong}${refused}${busy && ui.starting ? waiting("Waiting for the engine to start in this browser.") : ""}` +
    `<div class="actions quick-actions"${typedAny() ? "" : " data-held"}>${back ? BACK : "<span></span>"}${go}` +
    `</div></section>`
  );
}

/** Whether a figure of the part is typed or pasted yet: until one is, its Add press stays at the
 *  table's foot on a phone instead of riding over the paste box (3b, row 20). */
export const typedAny = (): boolean =>
  !!ui.pasted.trim() || Object.entries(app.state.typed).some(([k, v]) => k !== "kind" && !!String(v ?? "").trim());

const BACK = `<button type="button" class="link" data-first-back>${icon("arrow-left")}Back</button>`;

/** The ways to bring a part: its file dropped (a datasheet read with the user's key), and what
 *  came of it. */
function yourPartBody(): string {
  const local = api.mode() === "browser";
  const canRead = !local && app.setup.can_read;
  const read = `${dropZone(canRead, local)}${lastOutcome()}${howToRead(canRead, local)}`;
  return `<section class="path path-first">${read}</section>`;
}

/** Your part: drop it, or give its figures. */
function yourPart(): string {
  return `<h2 tabindex="-1">Your part</h2>${yourPartBody()}${quickTable()}`;
}

/** The application whose practice card is shown: the one picked from the tiles, else, with a
 *  part on the page, the design's own until the tiles are asked for again. */
function shownApplication(): DeviceSummary | undefined {
  const { state, setup } = app;
  const id = ui.firstPick || (state.devices.length && !ui.tiles ? state.application : "");
  return setup.devices.find((d) => d.id === id && d.practice);
}

/** The application step: the tiles, then the practice card of the application picked. With a
 *  part on the page it opens on the design's application, which the Applications press changes. */
export function applicationPanel(): string {
  if (isUnitApp(ui.firstPick) || (unitOn() && !ui.firstPick && !ui.tiles)) {
    // The design's own unit is walked on; another product picked is only shown until it is taken.
    const walking = unitOn() && shownUnit() === app.state.unit;
    return unitPractice(walking) + (walking ? nextButton(APPLICATION) : "");
  }
  const shown = shownApplication();
  const walking = app.state.devices.length > 0 && !unitOn();
  const body = shown ? practice(shown, walking) : question();
  // Walking its own application, the way on is the walk's; another one shown is taken by its own press.
  const own = walking && (!shown || shown.id === app.state.application) && !partAlone();
  return `${body}${own ? nextButton(APPLICATION) : ""}`;
}

/** The parts step on the first visit's own way in: drop the part, or give its figures. */
export const yourPartPanel = (): string => yourPart();

/** The first visit's own screens: the ways to bring your part once asked for, else the application. */
export const firstRunPanel = (): string => (ui.yourPart ? yourPart() : applicationPanel());
