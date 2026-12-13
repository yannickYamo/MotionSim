// What is under the drawing on the journey's own steps: on the design, the system beside its
// blocks, in a few quiet tiles in one row: source to shaft, and each block's loss. A figure an
// edit moved is lit once with its change.
// The part's figures and periods are the answer's, and wait for it.

import { APPLICATION, DESIGN, REQUIREMENTS } from "../steps";
import { app } from "../store";
import { unitOn } from "../unit/journey";
import { escape, sentence, watts } from "../format";
import { boardAnswer } from "./design";
import { put } from "./morph";
import { modifyOnStep } from "../actions/blockacts";

type Tile = { name: string; said: string };

/** ms: how long a figure an edit moved is lit with its change. */
const FLASH_MS = 600;

/** Each tile's last figure, and when and by how much it last moved. */
const seen = new Map<string, { said: string; at: number; by: string }>();

/** A new visit, for the tests: no figure has been seen. */
export const forgetTiles = (): void => seen.clear();

/** By how much a figure moved, in its own unit ("+2.1 W"; a share in points, "−0.3 pt"); "" where
 *  either is not a figure, or they are said in different units. */
export function deltaOf(was: string, now: string): string {
  const parse = (x: string) => /^(-?\d+(?:\.\d+)?)\s*(\S*)$/.exec(x.trim());
  const a = parse(was);
  const b = parse(now);
  if (!a || !b || a[2] !== b[2]) return "";
  const d = Number(b[1]) - Number(a[1]);
  const places = Math.max((a[1].split(".")[1] ?? "").length, (b[1].split(".")[1] ?? "").length);
  if (!d || Math.abs(d) < 0.5 * 10 ** -places) return "";
  return `${d > 0 ? "+" : "−"}${Math.abs(d).toFixed(places)} ${b[2] === "%" ? "pt" : b[2]}`.trim();
}

/** The tile's change, while it is lit: a figure an edit moved flashes with its change, once; drawn
 *  again inside the flash it carries on from where it was (`--flashed`). */
function flashOf(t: Tile): { cls: string; delta: string; style: string } {
  const none = { cls: "", delta: "", style: "" };
  // A tile held while the design is worked out again keeps the figure from before, to be moved from.
  if (t.said === "…") return none;
  const now = Date.now();
  const was = seen.get(t.name);
  if (!was || was.said !== t.said) {
    const by = was ? deltaOf(was.said, t.said) : "";
    seen.set(t.name, { said: t.said, at: by ? now : 0, by });
  }
  const s = seen.get(t.name)!;
  const since = now - s.at;
  if (!s.by || since >= FLASH_MS) return none;
  return {
    cls: " is-moved",
    delta: `<span class="tile-delta num">${escape(s.by)}</span>`,
    style: ` style="--flashed: ${since}ms"`,
  };
}

function tile(t: Tile): string {
  const f = flashOf(t);
  return (
    `<div class="readout journey-tile${f.cls}"${f.style}>` +
    `<dt>${escape(t.name)}</dt><dd>${escape(sentence(t.said))}${f.delta}</dd></div>`
  );
}

/** The losses of the path, by the block that holds them. */
const LOST_IN: Record<string, string> = {
  inverter: "Power switch",
  motor: "Motor",
  front_end: "Front end",
  link: "DC link",
  supplies: "Supply",
};

/** A block's name inside a sentence: "DC link" keeps its capitals. */
const lower = (name: string): string => (/^[A-Z]{2}/.test(name) ? name : name.toLowerCase());

/** The blocks a loss is said for, in the tiles' one order. */
const BLOCKS = [...new Set(Object.values(LOST_IN))];

const lostIn = (name: string): string => `Lost in the ${lower(name)}`;

/** The tiles held while the design is worked out: the front end's only on the mains. */
const held = (): Tile[] => [
  { name: "Source to shaft", said: "…" },
  ...BLOCKS.filter((name) => name !== "Front end" || app.state.supply === "mains").map((name) => ({
    name: lostIn(name),
    said: "…",
  })),
];

/** The design as a system, beside its blocks: source to shaft, and what each block loses. */
function systemTiles(): Tile[] {
  const a = boardAnswer();
  // Until the design is worked out the tiles hold their room, so nothing under them moves.
  if (!a?.efficiency || !a.losses) return held();
  const lost: Record<string, number> = {};
  for (const [k, w] of Object.entries(a.losses)) {
    const block = LOST_IN[k];
    if (block && (w ?? 0) > 0) lost[block] = (lost[block] ?? 0) + (w ?? 0);
  }
  // Each in the place held for it: a name never changes tiles when its figure comes.
  const each = BLOCKS.filter((name) => name in lost).map((name) => ({ name: lostIn(name), said: watts(lost[name]) }));
  return [{ name: "Source to shaft", said: `${(100 * a.efficiency).toFixed(1)} %` }, ...each];
}

// On the application and what it must do, the column beside already says the practice and the
// requirements: tiles there would say it twice, so the drawing takes the room instead (model.css).
const TILES: Record<number, () => Tile[]> = {
  [APPLICATION]: () => [],
  [REQUIREMENTS]: () => [],
  [DESIGN]: systemTiles,
};

/** The step's tiles under the drawing, or nothing. */
export function journeyLine(): string {
  // A unit has no shaft and no motor, and its design is worked out on its answer: tiles held for
  // a drive's figures would wait there for ever.
  if (unitOn()) return "";
  // Under Modify on a block's own step, the design's figures stay beside the block being changed.
  const tiles = (modifyOnStep() ? systemTiles() : TILES[app.state.step]?.()) ?? [];
  return tiles.map(tile).join("");
}

/** The tiles put again where the drawing is, once what they say has come (the design worked out
 *  after the step was drawn): the design's panel calls it as it draws. */
export function refreshJourneyLine(): void {
  const el = document.querySelector<HTMLElement>("#readouts");
  if (!el || !(app.state.step in TILES || modifyOnStep())) return;
  put(el, journeyLine());
}
