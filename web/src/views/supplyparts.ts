// A switching rail's power stage in the Supply door, under "Its parts": how it is built (the
// integrated converter proposed, or a controller with a MOSFET and a diode or a second MOSFET),
// each build with one line on what it is good and bad at here; then, for a build of parts, its
// switch and what rectifies beside it: the part proposed for the rail (made up by rule), one the
// user brought as the main switch is brought (a datasheet, a device file, its typed figures), or
// a diode by a few figures. What each part loses and how hot it settles is the engine's
// (power/auxstage.py), said under its choice.

import type { Build, PathPiece, StagePart } from "../api";
import { escape, sentence } from "../format";
import { soWhat } from "../sowhat";
import { SUPPLY_LIST } from "../stageparts";
import { app } from "../store";
import { diodeMissing, isStageRail } from "../supplyown";
import type { StageParts, StageRail } from "../supplyown";
import { field, tidyUnits } from "./html";
import { tryOwn } from "./stageparts";

const JUDGED = "Judged below with the rail's checks.";
const mw = (w: number): string => (w >= 1 ? `${w.toFixed(2)} W` : `${(1e3 * w).toFixed(0)} mW`);
/** A rail's loss as its lines write it: to a hundredth of a watt. */
const lost = (w: number): string => mw(Math.round(100 * w) / 100);

/** The rail's attributes on a press: which rail, and its name for the line that says what moved. */
const named = (r: PathPiece): string =>
  `data-rail-of="${escape(r.id ?? "")}" data-rail-name="${escape(r.name ?? "The rail")}"`;

/** The builds a rail's power stage can have, the one in force checked, each with its line. */
function buildsOf(r: PathPiece, mine: StageParts): string {
  const on = mine.build || "integrated";
  const choice = (b: Build) =>
    `<label><input type="radio" name="stage-build-${escape(r.id ?? "")}" value="${b.id}" ` +
    `data-supply-build="${b.id}" data-build-name="${escape(b.name)}" ${named(r)}${b.id === on ? " checked" : ""}/>` +
    `<span>${escape(sentence(b.name))}${b.proposed ? ' <span class="quiet">(proposed)</span>' : ""}</span>` +
    `<span class="kind-why">${escape(sentence(tidyUnits(b.said)))}.</span></label>`;
  return (
    `<fieldset class="way-ask"><legend>How is its power stage built?</legend>` +
    `<div class="segmented radios stage-builds" role="radiogroup" aria-label="How the power stage of ` +
    `${escape(r.name ?? "the rail")} is built">${(r.builds ?? []).map(choice).join("")}</div></fieldset>`
  );
}

/** What the choice decides and what makes it good or bad here, from the engine's sentences. */
function stageWhy(r: PathPiece, mine: StageParts): string {
  const builds = r.builds ?? [];
  const on = builds.find((b) => b.id === (mine.build || "integrated"));
  const base = builds.find((b) => b.id === "integrated");
  if (!on || !base) return "";
  const more = on.loss - base.loss;
  const hot = Math.max(...(r.stage?.parts ?? []).map((p) => p.tj));
  const settled = r.stage?.build === on.id;
  const slots = {
    stage_out: `${r.v_out ?? ""} V`,
    stage_w: lost(on.loss),
    stage_more: `${lost(Math.abs(more))} ${more >= 0 ? "more than" : "less than"}`,
    stage_tj: settled ? `${hot.toFixed(0)} °C` : null,
  };
  const block = app.setup.so_what?.supply_stage?.[r.kind ?? ""];
  const said = soWhat(block, { slots, facts: { stage: on.id }, waiting: !settled });
  return said ? `<p class="small door-said stage-why">${said}</p>` : "";
}

/** What a rail is built from now, in a few words: the integrated converter, or its switch and
 *  what rectifies beside it by their names (a proposed rectifier by its kind alone). */
function builtFrom(r: PathPiece, mine: StageParts): string {
  if (!mine.build) return "integrated converter";
  if (r.stage?.build !== mine.build) return "worked out with the design …";
  const said = (p: StagePart): string =>
    p.role === "switch" || !p.proposed ? p.name : p.diode ? "diode" : "synchronous MOSFET";
  return r.stage.parts.map(said).join(" + ");
}

/** The switching rails on the Supply's door, one line each: what it is built from now, and
 *  Change, which opens Modify on that rail's parts. "" where no rail takes parts. */
export function builtRows(rails: PathPiece[]): string {
  const mine = rails.filter((r) => isStageRail(r.id ?? "") && !!r.builds?.length);
  if (!mine.length) return "";
  const parts = app.state.railOwn.parts;
  const row = (r: PathPiece) => {
    const from = builtFrom(r, parts[r.id as StageRail]);
    return (
      `<li class="built-row" data-built="${escape(r.id ?? "")}">` +
      `<span class="built-rail">${escape(r.name ?? "")}</span>` +
      `<span class="built-from quiet" title="${escape(from)}">${escape(from)}</span>` +
      `<button type="button" class="link" data-supply-parts="${escape(r.id ?? "")}" ` +
      `aria-label="Change what ${escape(r.name ?? "the rail")} is built from">Change</button></li>`
    );
  };
  const chosen = mine.filter((r) => parts[r.id as StageRail].build);
  const settled = chosen.every((r) => r.stage);
  const slots = { stage_w: settled ? lost(chosen.reduce((w, r) => w + (r.loss ?? 0), 0)) : null };
  const known = { slots, facts: { built: chosen.length ? "parts" : "class" }, waiting: !settled };
  const why = soWhat(app.setup.so_what?.supply_stage?.rails, known);
  return (
    `<section class="built" aria-label="What each switching rail is built from">` +
    `${why ? `<p class="small built-why">${why}</p>` : ""}` +
    `<ul class="built-rows">${mine.map(row).join("")}</ul></section>`
  );
}

/** A part's line under its choice: what it loses and how hot it settles; its room held while the
 *  design is worked out with it. */
function partSaid(p: StagePart | undefined): string {
  if (!p) return `<p class="small quiet stage-part-said" aria-hidden="true">Worked out with the design …</p>`;
  const loses = [
    `${mw(p.conduction)} conducting`,
    p.switching > 0 ? `${mw(p.switching)} switching` : "",
    p.gate > 0 ? `${mw(p.gate)} to drive its gate` : "",
  ].filter(Boolean);
  const whose = p.proposed ? " Made up by rule, not a real part." : "";
  return (
    `<p class="small quiet stage-part-said">${escape(sentence(p.name))}: ${escape(loses.join(", "))}; ` +
    `${p.tj.toFixed(0)} °C of the ${p.tj_max.toFixed(0)} °C it is rated for.${whose}</p>`
  );
}

/** The parts the user brought for the supplies' rails, the latest first, by their names. */
function brought(): { id: string; name: string }[] {
  const lists = Object.entries(app.state.stageOwn).filter(([list]) => list.startsWith(`${SUPPLY_LIST}:`));
  const ids = [...new Set(lists.flatMap(([, x]) => x))].reverse();
  return ids.flatMap((id) => {
    const d = app.setup.devices.find((x) => x.id === id);
    return d ? [{ id, name: d.name }] : [];
  });
}

/** One choice of a part: the proposed one, or one brought. */
function partChoice(r: PathPiece, role: string, id: string, label: string, on: boolean): string {
  return (
    `<label><input type="radio" name="stage-${role}-${escape(r.id ?? "")}" value="${escape(id)}" ` +
    `data-supply-part="${escape(id)}" data-part-role="${role}" data-part-name="${escape(label)}" ${named(r)}` +
    `${on ? " checked" : ""}/>${escape(label)}</label>`
  );
}

/** A MOSFET of the stage: the proposed one or one the user brought, then the way to bring one. */
function mosfetPick(r: PathPiece, rail: StageRail, role: "switch" | "rectifier", legend: string): string {
  const mine = app.state.railOwn.parts[rail][role];
  const own = brought();
  const choices =
    partChoice(r, role, "", "Proposed for this rail", !own.some((p) => p.id === mine)) +
    own.map((p) => partChoice(r, role, p.id, p.name, p.id === mine)).join("");
  const now = r.stage?.parts.find((p) => p.role === role && !p.diode);
  return (
    `<fieldset class="way-ask rail-part"><legend>${legend}</legend>` +
    `<div class="segmented radios stage-part-pick" role="radiogroup" aria-label="${legend}">${choices}</div>` +
    `${partSaid(now)}${tryOwn(`${SUPPLY_LIST}:${rail}:${role}`)}</fieldset>`
  );
}

const DIODE_BOXES: [keyof StageParts["diode"], string, string, string][] = [
  ["v_rated", "Voltage rating", "V", "Its repetitive reverse voltage."],
  ["i_rated", "Current rating", "A", "Its mean forward current."],
  ["v_f", "Forward voltage", "V", "At about the current it carries here."],
  ["rth_jc", "Junction-to-case resistance", "K/W", "Not the junction-to-ambient figure."],
  ["q_rr", "Recovery charge", "nC", "Optional: empty for a Schottky diode."],
];

/** The stage's diode: the proposed one, or the user's by a few figures from its datasheet. */
function diodePick(r: PathPiece, rail: StageRail): string {
  const mine = app.state.railOwn.parts[rail];
  const choices =
    partChoice(r, "diode", "", "Proposed for this rail", !mine.diodeOwn) +
    partChoice(r, "diode", "own", "Its figures", mine.diodeOwn);
  const lack = diodeMissing(mine.diode);
  const boxes = mine.diodeOwn
    ? `<div class="fields stage-diode">` +
      DIODE_BOXES.map(([k, label, unit, help]) =>
        field(`railOwn.parts.${rail}.diode.${k}`, label, mine.diode[k], unit, help),
      ).join("") +
      `</div><p class="small supply-own-said" role="status">` +
      (lack ? `To judge it, give ${escape(lack)}. Until then the proposed diode stands.` : JUDGED) +
      `</p>`
    : "";
  const legend = r.kind === "flyback" ? "The diode on each output" : "Its diode";
  return (
    `<fieldset class="way-ask rail-part"><legend>${legend}</legend>` +
    `<div class="segmented radios stage-part-pick" role="radiogroup" aria-label="${legend}">${choices}</div>` +
    `${partSaid(r.stage?.parts.find((p) => p.diode))}${boxes}</fieldset>`
  );
}

/** What "Its parts" opens for a rail: its builds with what the choice decides, then its parts. */
export function stageOf(r: PathPiece): string {
  const rail = r.id ?? "";
  if (!isStageRail(rail) || !r.builds?.length)
    return `<p class="small quiet">Its power stage is worked out with the design.</p>`;
  const mine = app.state.railOwn.parts[rail];
  const fly = r.kind === "flyback";
  const parts = !mine.build
    ? ""
    : mosfetPick(r, rail, "switch", fly ? "Its primary switch" : "Its switch") +
      (mine.build === "diode"
        ? diodePick(r, rail)
        : mosfetPick(r, rail, "rectifier", fly ? "The MOSFET on each output" : "Its synchronous MOSFET"));
  return `${buildsOf(r, mine)}${stageWhy(r, mine)}${parts}`;
}
