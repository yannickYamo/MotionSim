// The control supplies opened in the Supply block's door: each rail proposed with its reason, one
// rail open at a time, under the Supply's Modify; for the rail open, how it is made: Ours, Another
// circuit (its chart), Its parts (how its power stage is built, and from which switch and
// rectifier), Its figures (its values, its voltage), A bought-in supply (or a rail the product
// already has, by a few figures). Whatever is not ours says it is the user's, judged with
// our checks.

import { SUPPLY_WAYS, supplyUi, wayOf } from "../actions/supplyblock";
import type { SupplyWay } from "../actions/supplyblock";
import type { PathPiece, PathStage } from "../api";
import { escape, sentence, tied } from "../format";
import { short } from "./pathline";
import { BUCK_RAILS } from "../link";
import { app } from "../store";
import { OWN_RAILS, missingOf } from "../supplyown";
import type { OwnRail } from "../supplyown";
import { field, passedFold, tidyUnits } from "./html";
import { stateRow, stateWord } from "./statebox";
import { unusualFlag, valuesOf, waysOf } from "./supplies";
import { railSchematic } from "./railschematic";
import { stageOf } from "./supplyparts";
import "./supplyblock.css";

export const YOURS = "Your figures, judged with our checks.";

const WAY_WORDS: Record<SupplyWay, string> = {
  keep: "Ours",
  another: "Another circuit",
  parts: "Its parts",
  own: "Its figures",
  bring: "A bought-in supply",
};

/** The rails a design makes by a way of its own choosing (bucks and the flyback). */
const MADE = ["flyback", ...BUCK_RAILS] as readonly string[];
const GATES = ["flyback", "gate_rail"];

/** The ways open to a rail: a high side's supply follows the gate-drive rail; the linear
 *  regulator has one way; every converter can be the user's own. */
export function waysFor(r: PathPiece): SupplyWay[] {
  const id = r.id ?? "";
  if (!(OWN_RAILS as readonly string[]).includes(id)) return ["keep"];
  return SUPPLY_WAYS.filter((w) => (w !== "another" && w !== "parts") || MADE.includes(id));
}

/** The worst rail first, else the first: the one the door opens on. */
function railOpen(rails: PathPiece[]): PathPiece {
  const mine = rails.find((r) => r.id === supplyUi.rail);
  if (mine) return mine;
  return rails.find((r) => r.level === "fail") ?? rails.find((r) => r.level === "caution") ?? rails[0];
}

/** One rail to open, as one choice among the rails: its name, and its state where it does not pass
 *  (the block's row says every rail holds once, D403). */
function railPick(r: PathPiece, open: boolean): string {
  const id = escape(r.id ?? "");
  const yours = r.own ? `&nbsp;<span class="quiet">(yours)</span>` : "";
  const state = r.level === "ok" ? "" : ` ${stateWord(r.level)}`;
  return (
    `<label><input type="radio" name="supply-rail" value="${id}" data-supply-rail="${id}"` +
    `${open ? " checked" : ""}/>${tied(escape(r.name ?? ""))}${yours}${state}</label>`
  );
}

/** How the rail is made, as one choice, the one in force checked. */
function wayChoice(r: PathPiece, way: SupplyWay): string {
  const id = escape(r.id ?? "");
  const named = `data-rail-of="${id}" data-rail-name="${escape(r.name ?? "The rail")}"`;
  const choice = (w: SupplyWay) =>
    `<label><input type="radio" name="supply-way" value="${w}" data-supply-way="${w}" ${named}` +
    `${w === way ? " checked" : ""}/>${WAY_WORDS[w]}</label>`;
  // The choice says what is chosen: the rail's voltage, asked as a question (D403).
  const ask = r.v_out ? `How do you want to supply ${short(r.v_out)} V?` : `How do you want to make ${r.name ?? "it"}?`;
  return (
    `<fieldset class="way-ask"><legend>${escape(ask)}</legend>` +
    `<div class="segmented radios supply-ways${waysFor(r).length > 4 ? " is-grid" : ""}" role="radiogroup" ` +
    `data-rail-ways aria-label="${escape(ask)}">${waysFor(r).map(choice).join("")}</div></fieldset>`
  );
}

/** The gate drive voltage, the gate-drive rail's own: the stage and its supplies are worked out at it. */
function gateVolts(r: PathPiece): string {
  const c = app.state.conditions;
  const help = c.v_drive
    ? "Entered, held: the stage and its supplies are worked out at it."
    : `Proposed: ${r.v_out ?? ""} V for the part. The stage and its supplies are worked out at what you enter.`;
  return `<div class="fields">${field("conditions.v_drive", "Gate drive voltage", c.v_drive, "V", help)}</div>`;
}

/** The logic rail's voltage: empty is 3.3 V. */
function logicVolts(): string {
  const own = app.state.railOwn.logic_v;
  const help = own.trim()
    ? "Entered, held: the logic and its regulator are judged at it. 1.2 to 5 V."
    : "Proposed: 3.3 V. Your controller's own, 1.2 to 5 V.";
  return `<div class="fields">${field("railOwn.logic_v", "Logic rail", own, "V", help)}</div>`;
}

/** A rail's own figures: a converter's values, the gate-drive rail's voltage, the logic's. */
function ownFigures(r: PathPiece): string {
  const id = r.id ?? "";
  if (id === "rail_33") return logicVolts();
  const values = (BUCK_RAILS as readonly string[]).includes(id) ? valuesOf(r) : "";
  return `${GATES.includes(id) ? gateVolts(r) : ""}${values}`;
}

const OWN_BOXES: [string, string, string, string][] = [
  ["v_out", "Output", "V", "The voltage it gives."],
  ["amps", "Rated current", "A", "What its datasheet rates it for."],
  ["efficiency_pct", "Efficiency", "%", "At about the load it carries; its heat is worked out from it."],
  ["v_in_min", "Input from", "V", "Empty for a rail the product already has."],
  ["v_in_max", "Input to", "V", "Its input range is judged against where its input goes."],
  ["start", "Starts at", "V", "Optional: the input from which it runs, where it is over its least."],
];

/** A supply of the user's own: a few figures from its datasheet, and what is still missing. */
function bringOwn(r: PathPiece): string {
  const rail = r.id as OwnRail;
  const mine = app.state.railOwn.supply[rail];
  const boxes = OWN_BOXES.map(([k, label, unit, help]) =>
    field(`railOwn.supply.${rail}.${k}`, label, mine[k as keyof typeof mine] as string, unit, help),
  ).join("");
  const lack = missingOf(mine);
  // Accepted and judged, never refused: where it does not hold here, said in one line, with ours.
  const worst = r.own
    ? (r.checks.find((c) => c.level === "fail") ?? r.checks.find((c) => c.level === "caution"))
    : null;
  const flag = worst ? unusualFlag(worst.message, `ours, ${(r.name ?? "the rail").toLowerCase()}`) : "";
  const said = lack
    ? `To judge it, give ${lack}. Until then the proposed rail stands.`
    : r.own
      ? "Judged below with the checks the proposed rail has."
      : "Being judged.";
  return (
    `<p class="small door-said">A bought-in supply, or a rail the product already has: a few figures from ` +
    `its datasheet.</p><div class="fields supply-own">${boxes}</div>` +
    `<p class="small supply-own-said" role="status">${escape(said)}</p>${flag}`
  );
}

/** What a way opens under the choice. */
function wayBody(r: PathPiece, way: SupplyWay): string {
  if (way === "another") return waysOf(r) || `<p class="small quiet">It is made one way only here.</p>`;
  if (way === "parts") return stageOf(r);
  if (way === "own") return ownFigures(r);
  if (way === "bring") return bringOwn(r);
  return "";
}

/** What a rail does, in the order it is read: "10 V at 192 mA from 44.8 to 54.6 V, 0.26 W lost at
 *  the worst", from the engine's "44.8 to 54.6 V in, 10 V at 192 mA, …"; a line of another shape as it is. */
function railSaid(said: string): string {
  const m = /^(.+?) in, (.+?) at (.+?), (.+)$/.exec(said);
  return tidyUnits(m ? `${m[2]} at ${m[3]} from ${m[1]}, ${m[4]}` : said);
}

/** Why the rail is made so, without the word the line already said: "Proposed: the common way" is
 *  "The common way". */
const whyOf = (why: string): string => sentence(tidyUnits(why.replace(/^proposed(:\s*|\s+)/i, "")));

/** The rail open: what it gives (or yours), why it is made so, its ways, and each check it is judged on. */
function railBody(r: PathPiece): string {
  const way = wayOf(r.id ?? "");
  // The rail's name is its picked option's, just over this line: only the user's own is said to be theirs.
  const whose = r.own ? "<b>Yours:</b> " : "";
  const why = r.why && !r.own ? `<p class="small quiet supply-why-line">${escape(whyOf(r.why))}.</p>` : "";
  const lead = `<p class="small door-said supply-proposed">${whose}${escape(sentence(railSaid(r.said)))}.</p>${why}`;
  // Under "Its parts" the rail is ours until a build of parts is taken.
  const ours = way === "keep" || (way === "parts" && !r.stage);
  const yours = !ours && !r.own ? `<p class="small supply-yours">${YOURS}</p>` : "";
  const follows =
    waysFor(r).length === 1
      ? `<p class="small quiet">It follows the gate-drive rail and the switch: change those.</p>`
      : wayChoice(r, way) + wayBody(r, way);
  // Each check that does not pass in full said in its row; those that pass, folded under their count.
  const said = (c: { message: string }) => escape(tidyUnits(`${sentence(c.message)}.`));
  const raised = (r.checks ?? []).filter((c) => c.level !== "ok").map((c) => stateRow(c.level, "", said(c)));
  const named = `aria-label="${escape(r.name ?? "")}: its checks"`;
  const passed = passedFold(
    (r.checks ?? []).filter((c) => c.level === "ok").map((c) => `<tr><td>${said(c)}</td></tr>`),
  );
  const list = (raised.length ? `<ul class="state-rows supply-checks" ${named}>${raised.join("")}</ul>` : "") + passed;
  const body = `${lead}${railSchematic(r)}${follows}${yours}${list}`;
  return `<div class="supply-rail" data-rail="${escape(r.id ?? "")}">${body}</div>`;
}

const watts = (w: number): string => (w >= 10 ? `${w.toFixed(0)} W` : `${w.toFixed(2)} W`);

/** The control supplies in Modify: the rails to open, the one open, then why they are made so and
 *  the order they come up in, folded. Nothing where there are none. */
export function supplyRails(aux: Pick<PathStage, "said" | "rails" | "drawn" | "loss" | "sequence"> | undefined) {
  const rails = aux?.rails ?? [];
  if (!aux || !rails.length) return "";
  const open = railOpen(rails);
  const drawn = aux.drawn !== undefined ? ` They draw ${watts(aux.drawn)}, ${watts(aux.loss ?? 0)} of it lost.` : "";
  // The choice first, the rail open under it; why the rails are made so and the order they come
  // up in, folded at the foot.
  const order = aux.sequence?.length
    ? `<p class="small quiet supply-order">Coming up: ${escape(aux.sequence.join("; "))}.</p>`
    : "";
  const why =
    `<details class="more supply-why" data-fold="supply-why"><summary>Why these rails, and their order</summary>` +
    `<p class="small">${escape(sentence(aux.said ?? ""))}.${escape(drawn)}</p>${order}</details>`;
  const pick =
    `<fieldset class="way-ask"><legend>Which rail?</legend>` +
    // Laid out evenly: up to three a row, four as two by two, never one left alone on a line.
    `<div class="segmented radios supply-rail-pick" role="radiogroup" aria-label="The control supplies' rails" ` +
    `style="--rails: ${rails.length === 4 ? 2 : Math.min(rails.length, 3)}">` +
    `${rails.map((r) => railPick(r, r === open)).join("")}</div></fieldset>`;
  return `<div class="supply-rails" data-supply-rails>${pick}${railBody(open)}${why}</div>`;
}
