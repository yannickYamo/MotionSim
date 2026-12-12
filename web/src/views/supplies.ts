// The control supplies under the power path: each rail, what it gives, what it loses and what
// it is built with, folded until asked for. And the path's own efficiency, source to shaft.

import type { Beside, PathAnswer, PathPiece, PathStage } from "../api";
import { escape, sentence } from "../format";
import { BUCK_RAILS, railValue } from "../link";
import { app } from "../store";
import { field } from "./html";
import { short } from "./pathline";
import { tradeoff } from "./tradeoff";
import type { TradePoint } from "./tradeoff";

const watts = (w: number): string =>
  w >= 10 ? `${w.toFixed(0)} W` : w >= 1 ? `${w.toFixed(1)} W` : `${w.toFixed(2)} W`;

/** Why a way is unusual on this design, else "": it does not pass here (its reason, the engine's),
 *  or it loses more and takes more room than the proposed way. */
function unusualWhy(c: Beside, ways: Beside[]): string {
  if (c.passes === false) return sentence(c.said);
  const best = ways.find((w) => w.proposed);
  if (!best || best.id === c.id || c.loss <= best.loss || c.volume <= best.volume) return "";
  return `It loses more and takes more room than the ${best.name}`;
}

/** The product the design is for, as its card names it, for "Not usual for …". */
export const productNamed = (): string =>
  app.setup.devices.find((d) => d.id === app.state.application)?.use ?? "this design";

/** One line under a choice taken that is unusual here: accepted and judged, said once. */
export function unusualFlag(why: string, usual: string): string {
  return (
    `<p class="small unusual-flag" role="status">Not usual for ${escape(productNamed())}: ` +
    `${escape(why.replace(/\.$/, "").replace(/^./, (x) => x.toLowerCase()))}; usual is ${escape(usual)}.</p>`
  );
}

/** The ways a rail can be made: the usual ones as one segmented control, ranked, the proposed one
 *  first and marked, each with one line why; the unusual ones folded under them, each with its
 *  reason (the motor's kinds' pattern), opened where one is chosen. The chart weighs them all. */
export function waysOf(r: PathPiece): string {
  const ways = r.beside ?? [];
  if (ways.length < 2 || !r.id) return "";
  const press = (c: TradePoint) =>
    `data-rail-of="${escape(r.id ?? "")}" data-rail-way="${escape(c.id)}"` +
    `${c.proposed ? ' data-rail-proposed="1"' : ""}` +
    ` data-rail-name="${escape(r.name ?? "")}" data-way-name="${escape(c.name)}"`;
  // What is checked is what the page asks for, so a press shows at once: the way chosen, else
  // the proposed one.
  const mine = (app.state as typeof app.state | null)?.railWays[r.id];
  const on = (c: Beside) => (mine ? c.id === mine : !!c.proposed) || (!ways.some((w) => w.proposed) && c.taken);
  const choice = (c: Beside, why = "") =>
    `<label><input type="radio" name="rail-${escape(r.id ?? "")}" value="${escape(c.id)}" ${press(c)}` +
    `${on(c) ? " checked" : ""}/>${escape(sentence(c.name))}` +
    `${c.proposed ? ' <span class="quiet">(proposed)</span>' : ""}` +
    `${why ? `<span class="kind-why">${escape(why)}.</span>` : ""}</label>`;
  const order = [...ways].sort(
    (x, y) => Number(!!y.proposed) - Number(!!x.proposed) || (x.score ?? 0) - (y.score ?? 0),
  );
  const usual = order.filter((c) => !unusualWhy(c, ways));
  const odd = order.filter((c) => unusualWhy(c, ways));
  const chosenOdd = odd.find(on);
  const fold = odd.length
    ? `<details class="more other-kinds rail-unusual"${chosenOdd ? " open" : ""}><summary>Unusual for ` +
      `${escape(productNamed())}<span class="quiet">each with the reason</span></summary>` +
      `<div class="segmented radios rail-ways">${odd.map((c) => choice(c, unusualWhy(c, ways))).join("")}` +
      `</div></details>`
    : "";
  const flag = chosenOdd ? unusualFlag(unusualWhy(chosenOdd, ways), `the ${usual[0]?.name ?? "proposed way"}`) : "";
  // What each other circuit gives is the chart's one line over it, never each sentence again (D403).
  return (
    `<fieldset class="way-ask"><legend>Which circuit?</legend>` +
    `<div class="segmented radios link-switch rail-ways" role="radiogroup" ` +
    `aria-label="How ${escape(r.name ?? "the rail")} is made">${usual.map((c) => choice(c)).join("")}</div>` +
    `</fieldset>${fold}${flag}` +
    tradeoff(
      order.filter((c) => c.passes !== false || c.taken),
      r.name ?? "The rail",
      press,
    )
  );
}

/** A buck rail's inductor and output capacitors, each in a box: empty takes the proposed value,
 *  said under it; an entered one is held, and the rail is worked out around it. */
export function valuesOf(r: PathPiece): string {
  const rail = BUCK_RAILS.find((id) => id === r.id);
  const now = r.figures;
  if (!rail || !now?.henry || !now.farad) return "";
  const mine = app.state.rails[rail];
  const said = (typed: string, si: number, unit: string) =>
    railValue(typed) ? "Entered and held. Empty it for the proposed value." : `Proposed: ${short(si * 1e6)} ${unit}.`;
  return (
    `<div class="fields rail-values">` +
    field(`rails.${rail}.henry_uh`, "Inductance", mine.henry_uh, "µH", said(mine.henry_uh, now.henry, "µH")) +
    field(`rails.${rail}.farad_uf`, "Output capacitance", mine.farad_uf, "µF", said(mine.farad_uf, now.farad, "µF")) +
    `</div>`
  );
}

/** One rail: its name and efficiency, what it gives, then each part it is built with. */
function railRow(r: PathPiece, pick: boolean): string {
  const share = r.efficiency !== undefined && r.kind !== "bootstrap" ? `${(100 * r.efficiency).toFixed(0)} %` : "";
  const head =
    `<div class="link-part-head"><span class="link-part-name">${escape(r.name ?? "")}</span>` +
    `<span class="quiet small rail-share">${share}</span></div>`;
  const parts = (r.parts ?? [])
    .map((p) => `<p class="small quiet link-said">${escape(p.name)}: ${escape(sentence(p.said))}.</p>`)
    .join("");
  const feeds = r.feeds?.length ? `<p class="small quiet link-said">Feeds ${escape(r.feeds.join(", "))}.</p>` : "";
  const taken = (r.beside ?? []).find((c) => c.taken);
  const others = (r.beside ?? [])
    .filter((c) => !c.taken)
    .map((c) => `<p class="small quiet link-said rail-way">As a ${escape(c.name)}: ${escape(c.said)}.</p>`)
    .join("");
  const made = taken && others && !pick ? `<p class="small quiet link-said">Made as a ${escape(taken.name)}.</p>` : "";
  const ways = pick ? valuesOf(r) + waysOf(r) : "";
  const why = r.why ? `<p class="small link-said rail-why">${escape(sentence(r.why))}.</p>` : "";
  return (
    `<li class="link-part" data-rail="${escape(r.id ?? "")}">${head}` +
    `<p class="small link-said">${escape(sentence(r.said))}.</p>${parts}${feeds}${made}${why}${ways}${others}</li>`
  );
}

/** What a fold of supplies is drawn from: a drive's stage, or the power unit's row. */
export type Supplies = Pick<PathStage, "said" | "loss" | "drawn" | "rails" | "sequence">;

/** A drive's supplies under its power path. */
export function supplies(a: PathAnswer): string {
  return suppliesFold(
    a.stages.find((s) => s.id === "aux"),
    "path-supplies",
    true,
  );
}

/** What the supplies draw and lose together, in a few words. */
function lostOf(aux: Supplies, count: number): string {
  const drawn = aux.drawn !== undefined ? `${watts(aux.drawn)} drawn, ` : "";
  return aux.loss !== undefined ? `${drawn}${watts(aux.loss)} lost in ${count} rails` : `${count} rails`;
}

/** The supplies opened: why they are made so, the order they come up in, then each rail.
 *  Nothing where there are none. `said`: what they draw and lose, said first. */
export function suppliesBody(aux: Supplies | undefined, pick = false, said = true): string {
  const rails = aux?.rails ?? [];
  if (!aux || !rails.length) return "";
  const order = aux.sequence?.length
    ? `<p class="small quiet link-said rail-order">Coming up: ${escape(aux.sequence.join("; "))}.</p>`
    : "";
  const rows = rails.map((r) => railRow(r, pick)).join("");
  const why = aux.said ? `<p class="small link-said">${escape(sentence(aux.said))}.</p>${order}` : order;
  const lost = said ? `<p class="small link-said">${escape(sentence(lostOf(aux, rails.length)))}.</p>` : "";
  return `${lost}${why}<ul class="link-parts" aria-label="The control supplies' rails">${rows}</ul>`;
}

/** The supplies, folded: what they draw and lose together, then each rail. */
export function suppliesFold(aux: Supplies | undefined, fold: string, pick = false): string {
  const rails = aux?.rails ?? [];
  if (!aux || !rails.length) return "";
  return (
    `<details class="more link-figures path-supplies" data-fold="${fold}">` +
    `<summary>Control supplies<span class="quiet">${lostOf(aux, rails.length)}</span></summary>` +
    `${suppliesBody(aux, pick, false)}</details>`
  );
}

/** Each stage's loss named as its tile under the drawing names it (views/journeyline.ts). */
const NAMES: Record<string, string> = {
  front_end: "front end",
  link: "DC link",
  supplies: "supply",
  inverter: "power switch",
  motor: "motor",
};

/** Source to shaft at the design point, with what each stage loses, the largest first. */
/** What a choice on the path moved, in one line, with the press that takes it back: each
 *  stage's loss that changed and the path's efficiency, against the answer before it. While
 *  the new answer is worked out the line holds its place. */
export function movedLine(what: string, before: PathAnswer | null, a: PathAnswer): string {
  const undo = `<button type="button" class="link" data-moved-undo="1">Undo</button>`;
  const line = (said: string) =>
    `<p class="small path-moved" role="status">${escape(sentence(what))}: ${said} ${undo}</p>`;
  const fine = (w: number) => (w >= 100 ? `${w.toFixed(0)} W` : w >= 10 ? `${w.toFixed(1)} W` : `${w.toFixed(2)} W`);
  if (a === before) return line("working out what moved.");
  if (!before?.losses || !a.losses) return line("worked out again.");
  const was = before.losses as Record<string, number | undefined>;
  const each = Object.entries(a.losses)
    .filter(([k, w]) => Math.abs((w ?? 0) - (was[k] ?? 0)) >= 0.005)
    .map(([k, w]) => `${NAMES[k] ?? k} ${fine(w ?? 0)} (was ${fine(was[k] ?? 0)})`);
  if (!each.length) return line("no loss moved.");
  const pct = (e?: number | null) => `${(100 * (e ?? 0)).toFixed(2)} %`;
  const whole =
    a.efficiency && before.efficiency ? `; source to shaft ${pct(a.efficiency)} (was ${pct(before.efficiency)})` : "";
  return line(`${escape(each.join(", "))}${escape(whole)}.`);
}

export function pathEfficiency(a: PathAnswer): string {
  if (!a.efficiency || !a.losses) return "";
  const each = Object.entries(a.losses)
    .filter(([, w]) => (w ?? 0) > 0)
    .sort(([, x], [, y]) => (y ?? 0) - (x ?? 0))
    .map(([k, w]) => `${NAMES[k] ?? k} ${watts(w ?? 0)}`);
  return (
    `<p class="small path-efficiency">Source to shaft at the design point: ` +
    `<span class="num">${(100 * a.efficiency).toFixed(1)} %</span>. Lost: ${escape(each.join(", "))}.</p>`
  );
}
