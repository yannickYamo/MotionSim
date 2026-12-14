// Every block's door opens on ours in two lines, what and why, then two actions (7e, Part C):
// Modify (the block's full panel, filled with ours) and Import (a file from a designer or a vendor).
// What a block was made with is said on its row ("modified", "imported from motor.yaml"), and Back
// to ours is one press.

import { escape } from "../format";
import { icon } from "../icons";
import { app, ui, underTest } from "../store";
import { UNIT_SLOT, usualSlot } from "../stagekeep";
import type { BlockId, DriveBlock } from "./blocks";
import { BLOCK_NAMES } from "./blocks";
import { settled } from "./consequences";
import { boardDoor } from "./boardfirst";
import type { Snap } from "./consequences";

export type Act = "keep" | "modify" | "import";

/** A board's own file, which every block's Import also takes: the block takes its own part from it. */
const BOARD_SAID = "Or your board file (KiCad .kicad_pcb, IPC-2581 .xml): this block takes its part from it.";
export const BOARD_ACCEPT = ".kicad_pcb,.xml,.cvg";

/** What each block's Import takes, in plain words, and the file input that takes it: one place
 *  per block. A board file is taken by every block's (BOARD_SAID), told by its kind when chosen. */
export const ACCEPTS: Record<DriveBlock, { said: string; accept: string; input: string }> = {
  budget: {
    said: "A load or drive cycle: a CSV of time against speed (and torque, where you have it).",
    accept: ".csv,text/csv,.txt",
    input: "data-mission-file",
  },
  front_end: {
    said: "Its switch's datasheet PDF (read as the parts step reads one) or a device file (.yaml, .json).",
    accept: "application/pdf,.pdf,.yaml,.yml,.json",
    input: 'data-part-file data-parts-for="front_end"',
  },
  switch: {
    said: "A datasheet PDF (read as the parts step reads one) or a device file (.yaml, .json).",
    accept: "application/pdf,.pdf,.yaml,.yml,.json",
    input: "data-part-file",
  },
  motor: {
    said: "A motor file from your designer: a MotionSim motor block (.json, .yaml) or its figures as CSV or JSON.",
    accept: ".json,.yaml,.yml,.csv,text/csv",
    input: 'data-block-import="motor"',
  },
  supply: {
    said: "Your rails' figures as CSV or JSON: each rail's output, rated current and efficiency.",
    accept: ".json,.csv,text/csv",
    input: 'data-block-import="supply"',
  },
  controller: {
    said: "Your controller's datasheet PDF, read on this machine with no model call.",
    accept: "application/pdf,.pdf",
    input: "data-controller-read",
  },
  control: {
    said: "Your own control code (C), run against the plant in the control lab.",
    accept: "",
    input: "",
  },
};

/** Where a figure came from, when not from ours: said in these words and never in the verdict's.
 *  "from your words" a figure Describe it read from the user's sentences (views/describe.ts);
 *  "found on your board" is a board file's (board/found.ts); "needed" is a figure the run
 *  still wants: it goes ahead on the proposal, said as such, never refused. */
export type Prov = "file" | "said" | "board" | "proposed" | "needed";
const PROV_WORDS: Record<Prov, string> = {
  file: "from your file",
  said: "from your words",
  board: "found on your board",
  proposed: "proposed",
  needed: "needed",
};
export const provTag = (p: Prov): string => `<span class="prov" data-prov="${p}">${PROV_WORDS[p]}</span>`;

/** The part under test is the user's: brought by them, not the application's own made-up part. */
export function partIsYours(): boolean {
  const { state } = app;
  // A unit: the part locked from the first screen holds one of its stages.
  if (state.unit)
    return !!ui.partLocked && Object.keys(UNIT_SLOT).some((l) => usualSlot(state.unit, l) === ui.partLocked);
  const lead = underTest();
  if (lead && lead === ui.partLocked) return true;
  return !!lead && lead !== state.application && state.added.includes(lead);
}

/** The word on a block's row for what it is made with, in the plan's words: "from your file" once a
 *  file gave it, "modified" once changed here (or a figure or part of the user's own in force);
 *  nothing while ours stands. The line under the row says the same word. */
export function rowWord(id: BlockId, own = false): string {
  // A part brought first, or into the switch's block, is the user's: said so on its row.
  if (id === "switch" && partIsYours() && !marks[id]) return "your part";
  const m = marks[id];
  if (m) return m.how === "imported" ? PROV_WORDS.file : m.how === "board" ? PROV_WORDS.board : "modified";
  return own ? "modified" : "";
}

/** A figure with where it came from. */
export interface Figure {
  label: string;
  value: string;
  prov: Prov;
}

/** What a block was made with since ours, and ours as it stood, to go back to in one press. */
export interface Mark {
  /** "board": taken from a board file (board/found.ts), said even where it moved no figure. */
  how: "modified" | "imported" | "board";
  file?: string;
  ours: string;
  /** The figures an import gave, each with where it came from. */
  figures?: Figure[];
  /** The design as it stood with ours, to say what the change moved. */
  before?: Snap;
}
export const marks: Partial<Record<BlockId, Mark>> = {};

/** The action shown open in each door: Keep until another is pressed. */
export const actNow: Partial<Record<BlockId, Act>> = {};

/** The parts of the page's state each block is made of, as paths: what Back to ours puts back.
 *  A block's own figures in the shared conditions are named one by one, so going back on one
 *  block never undoes another's. */
const SLICE: Record<DriveBlock, string[]> = {
  budget: [
    "load",
    "loadKind",
    "segments",
    "phases",
    "loadPicked",
    "loadTouched",
    "inertiaOwn",
    "conditions.v_dc",
    "conditions.link_own",
    "sink.c_link_uf",
  ],
  front_end: ["conditions.front_end", "conditions.fe_device", "conditions.fe_f_khz", "conditions.fe_tie"],
  switch: ["devices", "lead", "focus", "focusPicked", "conditions.f_khz", "conditions.parallel"],
  motor: ["kind", "motors", "motorOwn", "kindPicked", "pointOf"],
  supply: ["railWays", "rails", "railOwn", "link"],
  controller: ["controller"],
  control: [],
};

const root = (): Record<string, unknown> => app.state as unknown as Record<string, unknown>;

function getAt(path: string): unknown {
  let at: unknown = root();
  for (const k of path.split(".")) at = (at as Record<string, unknown> | undefined)?.[k];
  return at;
}

/** Held for a figure that was not there, so going back takes it away again. */
const NONE = "\u0000none";

function setAt(path: string, value: unknown): void {
  const keys = path.split(".");
  const last = keys.pop()!;
  let at = root();
  for (const k of keys) at = at[k] as Record<string, unknown>;
  if (value === NONE) delete at[last];
  else at[last] = value;
}

/** A unit's blocks are made of its file's parts: each block its own section, figure by figure
 *  where two blocks share one (the cells and the bus resistor, the boost and the bus it holds). */
const UNIT_SLICE: Partial<Record<BlockId, string[]>> = {
  solar: ["unit.solar"],
  battery: [
    "unit.pack.chemistry",
    "unit.pack.series",
    "unit.pack.capacity",
    "unit.pack.i_discharge",
    "unit.pack.i_charge",
  ],
  charger: ["unit.chargers"],
  dcdc: ["unit.boost.phases"],
  bus: ["unit.boost", "unit.pack.absorber"],
  inverter: ["unit.inverter", "unit.output"],
  output: ["unit.load", "unit.home", "unit.grid"],
  aux: ["unit.aux"],
};

const pathsOf = (id: BlockId): string[] => (app.state.unit && UNIT_SLICE[id]) || SLICE[id as DriveBlock];

const sliceOf = (id: BlockId): string => JSON.stringify(pathsOf(id).map((k) => getAt(k) ?? NONE));

/** Ours, held as it stands before the first change made through Modify or Import. */
export function holdOurs(id: BlockId): void {
  if (!marks[id]) marks[id] = { how: "modified", ours: sliceOf(id), before: settled.snap ?? undefined };
}

/** Whether the block has moved from ours since it was held. */
export const madeSince = (id: BlockId): boolean => !!marks[id] && marks[id].ours !== sliceOf(id);

/** Said once the change is made: modified, or imported from a file; nothing where nothing moved. */
export function markMade(id: BlockId, how: Mark["how"], file?: string, figures?: Figure[]): void {
  const m = marks[id];
  if (!m) return;
  if (m.ours === sliceOf(id) && how !== "board") {
    delete marks[id];
    return;
  }
  Object.assign(m, { how, file, figures });
}

/** Back to ours: the block's part of the state as it stood, and its mark gone. */
export function backToOurs(id: BlockId): boolean {
  const m = marks[id];
  if (!m) return false;
  const was = JSON.parse(m.ours) as unknown[];
  pathsOf(id).forEach((k, i) => setAt(k, was[i]));
  delete marks[id];
  actNow[id] = "keep";
  return true;
}

/** The row's line saying what the block was made with, where its figures came from, and the way
 *  back to ours. A board's mark is said once, on the row: its line names the file, the figures still
 *  wanted stay in view, and what the board gave folds under its count. */
export function markLine(id: BlockId): string {
  const m = marks[id];
  if (!m) return "";
  const from = m.file ? `, ${m.file}` : "";
  const said =
    m.how === "imported" ? `From your file${from}` : m.how === "board" ? `From ${m.file ?? "your board"}` : "Modified";
  const line = (f: Figure, tag = true) => {
    const used = f.prov === "needed" ? `, ours used: ${f.value}` : `: ${f.value}`;
    return `<li>${escape(f.label + used)}${tag ? ` ${provTag(f.prov)}` : ""}</li>`;
  };
  const all = m.figures ?? [];
  const found = m.how === "board" ? all.filter((f) => f.prov === "board") : [];
  const shown = all.filter((f) => !found.includes(f));
  const figs = shown.map((f) => line(f)).join("");
  const fold = found.length
    ? `<details class="more block-found" data-fold="found-${id}"><summary>${found.length} found on it</summary>` +
      `<ul class="plain small">${found.map((f) => line(f, false)).join("")}</ul></details>`
    : "";
  return (
    `<div class="block-mark" data-mark="${m.how}"><p><span>${escape(said)}</span>` +
    `<button type="button" class="link" data-block-ours="${id}">${icon("arrow-back-up")}Back to ours</button></p>` +
    (figs ? `<ul class="block-figs small">${figs}</ul>` : "") +
    fold +
    `</div>`
  );
}

/** What a door proposes, and why: two lines over its actions. */
export interface Ours {
  what: string;
  why: string;
  /** What such products are usually built with: on the why line's title. */
  usual?: string;
  /** Its "so what" on this design, as HTML (sowhat.ts): said in the why's place where there is one. */
  soWhat?: string | null;
}

/** Ours in two lines, what then why, while it is in force (a block changed says so on its mark
 *  line, with Back to ours); then Modify and Import, two buttons, each saying where it leads on its
 *  title. */
function actTiles(id: BlockId, ours: Ours, said: { modify: string; import: string }): string {
  const m = marks[id];
  // What is proposed is the row's own line, just over the door: the door says why, once (D402).
  const lines = m
    ? ""
    : `<div class="block-ours"><p class="ours-why small"${ours.usual ? ` title="${escape(ours.usual)}"` : ""}` +
      `>${ours.soWhat || escape(ours.why)}</p></div>`;
  const other = (a: "modify" | "import", name: string, glyph: string, on: boolean) =>
    `<button type="button" class="block-act" data-block-act="${id}" data-act="${a}" aria-pressed="${on}" ` +
    `title="${escape(said[a])}">${icon(glyph)}${name}</button>`;
  const label = escape(`${BLOCK_NAMES[id]}: modify it or import a file`);
  return (
    `${lines}<div class="block-acts" role="group" aria-label="${label}">` +
    other("modify", "Modify", "adjustments", m?.how === "modified") +
    other("import", "Import", "upload", actNow[id] === "import" || m?.how === "imported" || m?.how === "board") +
    `</div>`
  );
}

/** Import's drop zone: what it takes, in plain words, from ACCEPTS. */
export function dropFor(id: DriveBlock, extra = ""): string {
  const a = ACCEPTS[id];
  if (!a.input) return extra;
  return (
    `<label class="drop block-drop">${icon("upload")}<span><b>Drop a file, or press to choose one</b> ` +
    `<span class="quiet">${escape(a.said)} ${BOARD_SAID}</span></span>` +
    `<input type="file" class="sr" accept="${a.accept},${BOARD_ACCEPT}" ${a.input}/></label>${extra}${boardDoor(id)}`
  );
}

/** A door in the three actions: anything said before them, the actions, then the body of the
 *  one open (ours, or Import's drop zone; Modify opens the block's full panel). */
export function actsDoor(
  id: BlockId,
  ours: Ours,
  said: { modify: string; import: string },
  body: { keep: string; import: string },
  before = "",
): string {
  const on = actNow[id] === "import" ? "import" : "keep";
  return `${before}${actTiles(id, ours, said)}<div class="block-act-body" data-act-of="${id}">${body[on]}</div>`;
}
