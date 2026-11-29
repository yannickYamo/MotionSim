// The first visit asks one question: what the drive has to do. Each application is one press
// from its verdict, on a made-up part with the motor, point and load such a drive has; or the
// user starts from a part of their own. Your part is dropped as a file
// or given as the few figures a verdict needs, in a compact symbol, value, unit table that
// takes a pasted datasheet row; everything else is assumed and said to be.

import { api } from "../api";
import { escape, sentence } from "../format";
import { icon } from "../icons";
import { app, ui } from "../store";
import type { TypedField } from "../typedkind";
import { fieldsOf, kindOf } from "../typedkind";
import type { DeviceSummary } from "../api";
import { dropZone, howToRead, lastOutcome, ratingOf, spareExamples } from "./device";
import { kindSwitch } from "./typed";
import { waiting } from "./html";

/** Whether step 1 shows the first visit's question, or the ways to bring your part. */
export const firstRunShown = (): boolean => ui.firstRun && !app.state.devices.length;

/** One application to start from: what the drive does, over the made-up part such a drive is
 *  tried on. A press opens its verdict, on its usual motor, point and load. */
function appTile(d: DeviceSummary): string {
  const name = d.use ?? d.name.replace(/^made-up /, "");
  return (
    `<button type="button" class="app-tile" data-first-app="${escape(d.id)}">` +
    `<span class="app-name">${escape(sentence(name))}${icon("arrow-right")}</span>` +
    `<span class="app-said">${ratingOf(d)}</span></button>`
  );
}

/** The question: what the drive has to do, each application one press from its verdict, and
 *  beside them the other way in, a part of your own. */
function question(): string {
  const made = spareExamples();
  const apps = made.length
    ? `<div class="apps" role="group" aria-labelledby="apps-label">` +
      `<span class="pick-label" id="apps-label">Start from what it drives: a verdict in one press</span>` +
      `<div class="app-tiles">${made.map(appTile).join("")}</div>` +
      `<p class="quiet small">Each opens on a made-up part, with the motor, point and load such a drive has. ` +
      `Change any of them after.</p></div>`
    : "";
  const yours =
    `<button type="button" class="choice is-next" data-your-part>` +
    `<span class="choice-mark">${icon("upload")}</span>` +
    `<span class="choice-name">Start from your part${icon("arrow-right")}</span>` +
    `<span class="choice-said">Datasheet PDF, device file, a pasted row, or nine figures</span></button>`;
  return (
    `<h2 tabindex="-1" class="first-title">What does your drive have to do?</h2>` +
    `<p class="lead">Loss, Tj and the limit that sets them, on your motor, point and duty.</p>` +
    `${apps}<div class="choices">${yours}</div>`
  );
}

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
function quickTable(): string {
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
    `<button type="button" class="primary" data-quick-add ${busy ? 'disabled aria-busy="true"' : ""}>` +
    `${busy ? "Building the part" : "Add this part"}${icon("arrow-right")}</button>`;
  const assumed =
    `<p class="quiet small">${rest} more figures, the motor, the point and the load: ` +
    `assumed, each said with the verdict.</p>`;
  return (
    `<section class="path quick-path"><h3>Or its figures</h3>${paste}${kindSwitch(kind)}${table}${assumed}` +
    `${wrong}${refused}${busy && ui.starting ? waiting("Waiting for the engine to start in this browser.") : ""}` +
    `<div class="actions quick-actions"><button type="button" class="link" data-first-back>` +
    `${icon("arrow-left")}Back</button>${go}</div></section>`
  );
}

/** Your part: drop it, or give its figures. */
function yourPart(): string {
  const local = api.mode() === "browser";
  const canRead = !local && app.setup.can_read;
  return (
    `<h2 tabindex="-1">Your part</h2>` +
    `<section class="path path-first">${dropZone(canRead, local)}${lastOutcome()}` +
    `${howToRead(canRead, local)}</section>` +
    quickTable()
  );
}

/** Step 1 on a first visit. */
export function firstRunPanel(): string {
  return ui.yourPart ? yourPart() : question();
}
