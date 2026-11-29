// The first visit starts from the application. The user chooses one, is told what such drives
// are usually built with (the switch, the motor, the control, each with its reason), and then
// takes the made-up part of that class or brings a part of their own. From there the five steps
// are walked, filled in for the application. A part of one's own is dropped as a file or given
// as the few figures a verdict needs, in a compact symbol, value, unit table that takes a pasted
// datasheet row; everything else is assumed and said to be.

import { api } from "../api";
import { escape, ratio, sentence } from "../format";
import { icon } from "../icons";
import { app, ui } from "../store";
import type { TypedField } from "../typedkind";
import { fieldsOf, kindOf } from "../typedkind";
import type { DeviceSummary } from "../api";
import { dropZone, howToRead, lastOutcome, madeUpName, spareExamples } from "./device";
import { kindSwitch } from "./typed";
import { waiting } from "./html";

/** Whether step 1 shows the first visit's question, or the ways to bring your part. */
export const firstRunShown = (): boolean => ui.firstRun && !app.state.devices.length;

/** An application's name as its made-up part says it. */
const useOf = (d: DeviceSummary): string => sentence(d.use ?? d.name.replace(/^made-up /, ""));

/** One application to choose: its icon over its name. */
function appTile(d: DeviceSummary): string {
  return (
    `<button type="button" class="app-tile" data-first-app="${escape(d.id)}">` +
    `<span class="app-mark">${icon(d.practice?.icon ?? "engine")}</span>` +
    `<span class="app-name">${escape(useOf(d))}</span></button>`
  );
}

/** The first screen: the applications, and a way in for one that is not among them. */
function question(): string {
  const made = spareExamples();
  const other =
    `<button type="button" class="app-tile is-other" data-first-own>` +
    `<span class="app-mark">${icon("category-plus")}</span>` +
    `<span class="app-name">Something else</span></button>`;
  return (
    `<h2 tabindex="-1" class="first-title" id="apps-label">Choose an application</h2>` +
    `<div class="app-tiles" role="group" aria-labelledby="apps-label">${made.map(appTile).join("")}${other}</div>`
  );
}

/** The application chosen: what its drives are usually built with, and the part to go on with. */
function practice(d: DeviceSummary): string {
  const rows = (d.practice?.rows ?? [])
    .map(
      (r) =>
        `<div class="practice-row"><dt>${escape(r.name)}</dt>` +
        `<dd><span class="practice-what">${escape(sentence(r.what))}</span>` +
        `<span class="practice-why">${escape(sentence(r.why))}.</span></dd></div>`,
    )
    .join("");
  const made =
    `<button type="button" class="choice is-next" data-first-use>` +
    `<span class="choice-mark">${icon(d.practice?.icon ?? "engine")}</span>` +
    `<span class="choice-name">Use the switch we propose${icon("arrow-right")}</span>` +
    `<span class="choice-said">${madeUpName(d)} · ${ratio(d.i_nominal)} A rated · not a real part</span></button>`;
  const own =
    `<button type="button" class="choice" data-first-own>` +
    `<span class="choice-mark">${icon("upload")}</span>` +
    `<span class="choice-name">Bring your own part${icon("arrow-right")}</span>` +
    `<span class="choice-said">Datasheet PDF, device file, a pasted row, or nine figures</span></button>`;
  return (
    `<button type="button" class="ghost first-back" data-first-pick-back>${icon("arrow-left")}Applications</button>` +
    `<h2 tabindex="-1" class="first-title">${escape(useOf(d))}</h2>` +
    `<p class="lead">Common practice for this application.</p>` +
    `<dl class="practice">${rows}</dl>` +
    `<div class="choices">${made}${own}</div>`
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
  if (ui.yourPart) return yourPart();
  const picked = app.setup.devices.find((d) => d.id === ui.firstPick && d.practice);
  return picked ? practice(picked) : question();
}
