// The model's words and presses: where you are (the trail), the part you are on (its state, why,
// and what you can do there), and the parts themselves as a row of doors, each with its state in
// words, then the bench and the Design Pack at the journey's end.

import { escape } from "../format";
import { app } from "../store";
import { icon } from "../icons";
import { BLOCK_NAMES } from "./focus";
import type { BlockId } from "./focus";
import { NAMES } from "./input";
import type { DoorState } from "./input";

export type Level = "product" | "board" | "stage" | "schematic";

const WORD: Record<string, string> = { ok: "Passes", caution: "Needs a change", fail: "Ruled out" };

export interface ChromeState {
  level: Level;
  door: string | null;
  product: string;
  doors: string[];
  states: Record<string, DoorState>;
  /** The door has a drawing on the page to turn into. */
  hasSchematic: boolean;
  /** The door's set-up can be opened. */
  canSetUp: boolean;
  /** The door is on the board, so the trail goes through it. */
  onBoard: boolean;
  /** A power unit: its stages go by the names its own answer gives them. */
  unit?: boolean;
  /** The places at the journey's end that are on the page (the lab, the twin, the Design Pack). */
  places?: string[];
  /** How far the design has taken shape: its parts are named once it is designed. */
  shape?: "part" | "board" | "product" | "duty" | "design";
}

let unitNow = false;
/** A door's name: a unit's by its blocks' names, as its panel says them (a product on the grid
 *  has no outlets of its own to name). */
function name(id: string): string {
  if (!unitNow) return NAMES[id] ?? id;
  if (id === "output" && app.state.unit?.grid) return "Filter, home and grid";
  return BLOCK_NAMES[id as BlockId] ?? NAMES[id] ?? id;
}

/** A door's state: a pass by its mark (the word kept for the screen reader), else in words. */
function stateMark(level: string, said?: string): string {
  if (!level) return "";
  if (level === "ok")
    return `<span class="model-state ok">${icon("circle-check")}<span class="sr-only">${WORD.ok}</span></span>`;
  // The door's own word where it has one: a pass with a design action says "Passes", in the caution's tint.
  return `<span class="model-state ${level}">${escape(said ?? WORD[level])}</span>`;
}

const PLACES: [string, string][] = [
  ["lab-place", "Control lab"],
  ["bench-place", "Bench rehearsal"],
  ["unit-twin", "Through time"],
  ["pack-place", "Design Pack"],
];

/** The strip before the design: what is drawn so far, where there is something to say. Its room is
 *  the doors'. The product alone says nothing: the drawing is its own caption. */
const SHAPING: Record<string, string> = {
  board: "Your board as read, the blocks found on it lit.",
  duty: "Sized by what it must do.",
};

function crumbs(c: ChromeState): string {
  const trail: [Level, string][] = [["product", c.product]];
  if (c.level === "board" || (c.level !== "product" && c.onBoard)) trail.push(["board", "Board"]);
  if (c.door && (c.level === "stage" || c.level === "schematic")) trail.push(["stage", name(c.door)]);
  if (c.level === "schematic") trail.push(["schematic", "Schematic"]);
  const items = trail.map(([l, words]) => {
    const here = l === c.level ? ' aria-current="location"' : "";
    return `<button type="button" class="model-crumb" data-model-level="${l}"${here}>${escape(words)}</button>`;
  });
  return `<nav class="model-crumbs" aria-label="Where you are on the product">${items.join("")}</nav>`;
}

/** The part you are on: its name, its state in words and why, and what can be done there. */
function card(c: ChromeState): string {
  if (!c.door || (c.level !== "stage" && c.level !== "schematic")) return "";
  const s = c.states[c.door];
  const level = s && WORD[s.level] ? s.level : "";
  const word = level ? `<span class="model-state ${level}">${escape(s?.word ?? WORD[level])}</span>` : "";
  const why = s?.why ? `<p class="model-why">${escape(s.why)}</p>` : "";
  const schematic =
    c.level === "stage" && c.hasSchematic
      ? `<button type="button" class="model-act primary" data-model-level="schematic">Its schematic</button>`
      : "";
  const setUp = c.canSetUp
    ? `<button type="button" class="model-act" data-model-setup="${escape(c.door)}">Set it up</button>`
    : "";
  return (
    `<aside class="model-card${level ? ` is-${level}` : ""}" aria-label="${escape(name(c.door))}">` +
    `<p class="model-card-head"><strong>${escape(name(c.door))}</strong>${word}</p>${why}` +
    `<p class="model-acts">${schematic}${setUp}</p></aside>`
  );
}

function doors(c: ChromeState): string {
  if (c.shape && c.shape !== "design") {
    const said = SHAPING[c.shape];
    return said ? `<div class="model-doors model-shaping"><p>${said}</p></div>` : "";
  }
  const door = (id: string) => {
    const s = c.states[id];
    const level = s && WORD[s.level] ? s.level : "";
    const word = stateMark(level, s?.word);
    const on = c.door === id ? "true" : "false";
    const cls = `model-door${level ? ` is-${level}` : ""}`;
    const attrs = `class="${cls}" data-model-door="${escape(id)}" aria-pressed="${on}"`;
    return `<button type="button" ${attrs}>${escape(name(id))}${word}</button>`;
  };
  // Only the places the page has: a press must always go somewhere.
  const here = PLACES.filter(([id]) => (c.places ?? []).includes(id));
  const ends = here.length
    ? `<span class="model-sep" aria-hidden="true"></span>` +
      here
        .map(
          ([id, words]) =>
            `<button type="button" class="model-door model-end" data-model-place="${id}">${words}</button>`,
        )
        .join("")
    : "";
  // At the schematic the drawing holds the whole box: the way back is the strip's first press,
  // named as the strip names the part.
  const back =
    c.level === "schematic" && c.door
      ? `<button type="button" class="model-door model-back" data-model-level="stage">` +
        `Back to ${escape(name(c.door))}</button>` +
        `<span class="model-sep" aria-hidden="true"></span>`
      : "";
  return (
    `<div class="model-doors" role="toolbar" aria-label="The parts of your product">` +
    `${back}${c.doors.map(door).join("")}${ends}</div>`
  );
}

export function chromeMarkup(c: ChromeState): string {
  unitNow = !!c.unit;
  return `<div class="model-top">${crumbs(c)}${card(c)}</div>${doors(c)}`;
}

/** Arrows move between the doors, as in any toolbar. */
export function arrows(e: KeyboardEvent): void {
  const t = e.target as HTMLElement;
  if (!t.matches(".model-doors button") || !["ArrowLeft", "ArrowRight", "Home", "End"].includes(e.key)) return;
  const all = [...(t.parentElement?.querySelectorAll<HTMLElement>("button") ?? [])];
  const i = all.indexOf(t);
  const next = e.key === "Home" ? 0 : e.key === "End" ? all.length - 1 : i + (e.key === "ArrowRight" ? 1 : -1);
  all[(next + all.length) % all.length]?.focus();
  e.preventDefault();
}
