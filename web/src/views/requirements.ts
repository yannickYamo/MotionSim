// "What it must do": the application's three to five requirements in the product's own words,
// each proposed for its class or entered (held until its box is emptied, D324), with its unit
// and one line of why; what the last change moved, with Undo; and the one primary that keeps
// them and goes on to the design.

import type { Requirement } from "../api";
import { escape, sentence } from "../format";
import { NEXT_WORDS, REQUIREMENTS } from "../steps";
import { nextButton } from "./rail";
import { needsSupply } from "./needssupply";
import { unitOn } from "../unit/journey";
import { app, ui, underTest } from "../store";
import { icon } from "../icons";
import { ratingOf } from "./device";
import { partIsYours, provTag } from "./blockacts";
import { figure, movedSaid, reqAsked, reqMoved, reqWrong, requirementsNow } from "../engine/requirements";

/** The id a requirement's box goes by on the page. */
const idOf = (r: Requirement): string => `req-${r.key.replace(/[^a-z0-9]/gi, "-")}`;

/** What a requirement's box says under it: why it is proposed so; an entered one says so first,
 *  with its proposal. That each is proposed for its class is said once, over them. */
function whose(r: Requirement): string {
  const held = r.entered ? `Entered, held; proposed ${figure(r.proposed, 4)} ${r.unit}. ` : "";
  return `${held}${sentence(r.why)}.`;
}

/** After Describe it, where each figure came from: the user's words (still as drafted), else proposed. */
function tagOf(r: Requirement): string {
  if (!ui.drafted.length) return "";
  return ` ${provTag(r.entered && ui.drafted.includes(r.key) ? "said" : "proposed")}`;
}

/** One requirement: its name, its box with its unit, and what it says. */
function requirementField(r: Requirement): string {
  const id = idOf(r);
  const wrong = reqWrong.get(r.key);
  const value = wrong ? wrong.text : figure(r.value);
  // Never refused in silence: the limit, and the figure the design keeps meanwhile, at the box.
  const said = wrong ? `<p class="said-wrong" id="${id}-e">${escape(`${wrong.why} ${keptOf(r)}.`)}</p>` : "";
  const by = `${id}-h${wrong ? ` ${id}-e` : ""}`;
  const input =
    `<input id="${id}" data-req="${escape(r.key)}" inputmode="decimal" autocomplete="off" ` +
    `value="${escape(value)}" aria-describedby="${by}"${wrong ? ' aria-invalid="true"' : ""}/>`;
  const control = `<div class="control">${input}<span class="unit">${escape(r.unit)}</span></div>`;
  const help = `<p class="help" id="${id}-h">${escape(whose(r))}</p>`;
  const marked = (wrong ? " is-wrong" : "") + (r.entered ? " is-entered" : "");
  const label = `<label for="${id}">${escape(r.label)}${tagOf(r)}</label>`;
  return `<div class="field${marked}">${label}${control}${help}${said}</div>`;
}

/** The application's Mains requirement: the mains' voltage it plugs into. */
export const isMains = (r: Requirement): boolean => r.key.endsWith(".mains");

/** What the last change moved, with the press that takes it back. */
function movedLine(): string {
  const m = reqMoved.now;
  if (!m) return "";
  const undo = `<button type="button" class="link" data-req-undo="1">Undo</button>`;
  return `<p class="small path-moved" role="status">${escape(sentence(m.what))}: ${escape(movedSaid(m))} ${undo}</p>`;
}

/** A part brought first stands locked as the design's switch: said over what it must do, the
 *  figures below proposed around it. */
function partLocked(): string {
  if (unitOn() || !partIsYours()) return "";
  const part = app.setup.devices.find((d) => d.id === underTest());
  if (!part) return "";
  return (
    `<p class="small part-locked">${icon("cpu")}<span class="part-locked-said">Your part, kept:</span>` +
    `<b title="${escape(part.name)}">${escape(part.name)}</b> <span class="quiet">${ratingOf(part)}</span></p>`
  );
}

/** The figure a requirement out of its bounds leaves in force: "Kept: 151 N·m". */
const keptOf = (r: Requirement): string => `Kept: ${figure(r.value)} ${r.unit}`;

/** The one primary, at the foot as on every step: every requirement as it stands kept, and on
 *  to the design ("Keep these and design it"), with Back beside it. With a figure out of its
 *  bounds the press names the figure kept in its place, and is described by the limit at its box. */
function keep(): string {
  const bar = nextButton(REQUIREMENTS);
  const rows = requirementsNow()?.requirements.filter((r) => reqWrong.has(r.key)) ?? [];
  if (!rows.length) return bar;
  const words =
    rows.length === 1
      ? `Design it with ${figure(rows[0].value)} ${rows[0].unit} kept`
      : `Design it with ${rows.length} figures kept`;
  const by = rows.map((r) => `${idOf(r)}-e`).join(" ");
  return bar.replace(
    `>${NEXT_WORDS[REQUIREMENTS]}`,
    ` aria-describedby="${by}" data-kept="${rows.length}">${escape(words)}`,
  );
}

/** The step's body: what the product must do, each requirement proposed or entered. */
export function requirementsPanel(): string {
  const head = `<h2 tabindex="-1">What it must do</h2>${partLocked()}`;
  const a = requirementsNow();
  if (!a) {
    const said = reqAsked.fault ? `Not read: ${reqAsked.fault}` : "Reading what it must do.";
    return `<section class="requirements">${head}<p class="small" role="status">${escape(said)}</p></section>${keep()}`;
  }
  const lead =
    `<p class="small door-said">${escape(a.label)}: each figure proposed for its class, with why. ` +
    `Change any and the design follows; empty a box for its proposal.</p>`;
  // The mains' voltage stands with the kind of supply: one place for what it runs from.
  const mains = a.requirements.find(isMains);
  const rest = a.requirements.filter((r) => !isMains(r));
  const fields = rest.length ? `<div class="fields">${rest.map(requirementField).join("")}</div>` : "";
  const body = a.requirements.length
    ? `${lead}${fields}${movedLine()}`
    : `<p class="small">${escape(a.label)}: its load is sized from the design point, so nothing more is asked.</p>`;
  const runs = unitOn()
    ? ""
    : `<section class="needs-supply" aria-labelledby="needs-supply-h"><h3 id="needs-supply-h">What it runs from</h3>` +
      `${needsSupply(mains ? requirementField(mains) : "")}</section>`;
  return `<section class="requirements">${head}${body}${runs}</section>${keep()}`;
}

/** What was asked, in a few words for the budget's door: each requirement with its figure, the
 *  entered ones said so ("torque held 151 N·m, joint speed 20 rpm, hold 2 s"). Empty until the
 *  requirements are known. */
export function requirementsSaid(): string {
  const a = requirementsNow();
  if (!a?.requirements.length) return "";
  return a.requirements
    .map((r) => `${r.label.toLowerCase()} ${figure(r.value, 4)} ${r.unit}${r.entered ? " (yours)" : ""}`)
    .join(", ");
}
