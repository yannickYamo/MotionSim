// The first visit's presses: an application chosen, the part to go on with, and a part of the
// user's own typed into the compact table.

import { carry } from "../control/carry";
import { addTyped } from "../actions/parts";
import { middleOf } from "../pasted";
import { save } from "../state";
import { goTo } from "../actions";
import { APPLICATION, DEVICE, MOST, REQUIREMENTS } from "../steps";
import { app, draw, picked, res, ui } from "../store";
import type { DescribeDraft } from "../store";
import { posted } from "../chat/chat";
import { partAlone } from "../views/partfirst";
import { useUnit } from "../unit/presses";
import { at } from "../views/html";
import { partsChanged } from "./redraw";
import { dropUnit, isUnitApp, unitOn } from "../unit/journey";
import { suggestFor } from "../engine/suggest";
import { joinStage, useStagePart } from "../stageparts";
import { board } from "../views/design";

export function bringExample(made: string): void {
  const { state } = app;
  state.devices = [...new Set([...state.devices, made])].slice(-MOST);
  state.added = [...new Set([...state.added, made])];
  save(state);
  partsChanged();
  // Brought first, the keyboard and the eye go to the applications it is ranked against.
  const ranked = at<HTMLElement>("#part-first-h");
  if (ranked) return ranked.focus();
  (at(`[data-drop-device="${made}"]`) ?? at("#panel h2"))?.focus({ preventScroll: true });
}

/** The first visit's own part: the ways to bring it, and the compact table, on the parts step. */
function openYourPart(): void {
  ui.yourPart = true;
  if (app.state.step !== DEVICE) goTo(DEVICE);
  else draw.panel();
  at<HTMLElement>("#drop")?.focus({ preventScroll: true });
}

/** Back from the first visit's own part to the application it was for. */
function firstBack(): void {
  ui.yourPart = false;
  goTo(APPLICATION);
}

/** The first visit's application, chosen: what its drives are built with is said next. */
function firstApp(el: HTMLElement): void {
  const made = el.dataset.firstApp;
  if (!made) return;
  ui.firstPick = made;
  ui.tiles = false;
  ui.drafted = []; // an application chosen from its tile has no draft behind it
  board.open = ""; // a new product's design opens with every block shut
  draw.panel();
  draw.stage();
  at<HTMLElement>("#panel h2")?.focus({ preventScroll: true });
}

/** Back to the applications. */
function firstPickBack(): void {
  ui.firstPick = "";
  ui.tiles = true;
  draw.panel();
  draw.stage();
  at<HTMLElement>("#panel h2")?.focus({ preventScroll: true });
}

/** A drive chosen, or a part of one's own (a drive's too): the unit, where it was the
 *  application, is put away, and the drive's own suggestions are asked as on opening. */
function leaveUnit(): void {
  if (!unitOn()) return;
  dropUnit();
  void suggestFor();
}

/** The application shown on its step: the one picked, else the design's own. */
const shownApplication = (): string =>
  ui.firstPick || (app.state.devices.length && !ui.tiles && !unitOn() ? app.state.application : "");

/** The application's made-up part taken: it becomes the design, with the motor, point and load
 *  such a drive has, and the walk goes on to the power path. */
export function firstUse(): void {
  const made = shownApplication();
  if (!made) return;
  const { state } = app;
  leaveUnit();
  ui.firstRun = false;
  ui.yourPart = false;
  ui.firstPick = "";
  ui.tiles = false;
  ui.partLocked = "";
  picked.id = "";
  // Another application is another drive: a part chosen for the last one's front end is let go.
  // So is the control lab's scheme, test and edits: the lab opens on the one chosen for this drive.
  if (state.application !== made) {
    state.conditions.fe_device = "";
    carry.clear();
  }
  state.application = made;
  if (state.lead !== made || !state.devices.includes(made)) {
    // The application's motor and point are what was asked for, not figures that moved under
    // the user: nothing is said of them moving, and nothing offers to put the old ones back.
    ui.firstApp = made;
    state.devices = [...new Set([made, ...state.devices])].slice(0, MOST);
    state.added = [...new Set([...state.added, made])];
    state.lead = made;
    res.suggestion = null;
    save(state);
    partsChanged();
  }
  goTo(REQUIREMENTS);
}

/** One of the first screen's ways in pressed: its body under them. A part brought after Start
 *  from a part is told apart from those already on the page. */
function wayPress(el: HTMLElement): void {
  const way = el.dataset.way as typeof ui.way;
  ui.way = way;
  ui.partFirst = way === "part" ? [...app.state.added] : null;
  ui.preview = "";
  draw.panel(true);
  draw.stage();
  at<HTMLElement>(`[data-way="${way}"]`)?.focus({ preventScroll: true });
}

/** The part's application chosen from its ranking, or none: the part locked in as the user's, the
 *  rest proposed around it, and on to what it must do, then the design block by block, as an
 *  application's journey goes (never straight to the answer). */
function partApp(el: HTMLElement): void {
  const part = partAlone();
  if (!part) return;
  const { state } = app;
  const made = el.dataset.partApp ?? "";
  // A unit ranked for the part opens as a unit, the part in its inverter stage (the stage its rating
  // was ranked against), through the stages' own "Use this part"; the other stages stay proposed.
  if (isUnitApp(made)) {
    Object.assign(ui, { partFirst: null, preview: "", way: "app", firstPick: made, partLocked: part.id });
    return void useUnit().then(() => {
      joinStage("inverter", part.id);
      useStagePart("inverter", part.id);
    });
  }
  leaveUnit();
  // So is the control lab's scheme, test and edits: the lab opens on the one chosen for this drive.
  if (state.application !== made) {
    state.conditions.fe_device = "";
    carry.clear();
  }
  state.application = made;
  state.devices = [part.id];
  state.lead = part.id;
  Object.assign(ui, { partFirst: null, firstRun: false, firstPick: "", tiles: false, preview: "", way: "app" });
  ui.partLocked = part.id;
  ui.drafted = [];
  // Asked for here, nothing moves under the user: no note of figures that followed the part.
  ui.firstApp = part.id;
  res.suggestion = null;
  save(state);
  partsChanged();
  goTo(REQUIREMENTS);
}

/** Describe it: the words sent to the chat for a draft; the draft, or why none came, shown. */
async function describeGo(): Promise<void> {
  const words = ui.draftWords.trim();
  if (!words || ui.drafting) return;
  Object.assign(ui, { drafting: true, draft: null, draftSaid: "" });
  draw.panel(true);
  try {
    const out = await posted("POST", { message: words, draft: true });
    ui.draft = (out.draft as DescribeDraft | null) ?? null;
    ui.draftSaid = typeof out.reply === "string" ? out.reply : "";
  } catch (e) {
    ui.draftSaid = `Not drafted: ${e instanceof Error ? e.message : String(e)}. Try again.`;
  }
  ui.drafting = false;
  // The schematic beside it fills in with what the draft names (views/stage.ts firstPlate).
  draw.panel(true);
  draw.stage();
  at<HTMLElement>("#draft-h, [data-describe-go]")?.focus({ preventScroll: true });
}

/** Build it: the draft's product taken as the application is, with the figures it said put in as
 *  the user's requirements, each tagged on "What it must do". A unit's product opens as a unit. */
function draftBuild(): void {
  const d = ui.draft;
  if (!d?.product) return;
  const said = d.requirements.filter((r) => r.prov === "said" && r.value !== null);
  app.state.requirements = said.length ? Object.fromEntries(said.map((r) => [r.key, r.value!])) : undefined;
  ui.drafted = said.map((r) => r.key);
  ui.preview = "";
  if (isUnitApp(d.product)) {
    ui.firstPick = d.product;
    return void useUnit();
  }
  ui.firstPick = d.product;
  firstUse();
}

/** Where the pointer was last pressed, to tell a hover from a list drawn under a still pointer. */
let pressedAt = "";
const at2 = (e: PointerEvent): string => `${e.clientX},${e.clientY}`;

/** A press noted; true for it, and for a pointer event where the pointer has not moved since. */
function stillPointer(e: Event): boolean {
  if (e.type === "pointerdown") pressedAt = at2(e as PointerEvent);
  return e.type === "pointerdown" || (!!e.type?.startsWith("pointer") && at2(e as PointerEvent) === pressedAt);
}

/** The tile under the pointer or the keyboard, or an application ranked for a part: its product
 *  drawn beside them. One preview, two callers: the first screen's tiles and Start
 *  from a part's ranking. Away from the ranking, the part's own schematic comes back. */
export function previewTile(e: Event): void {
  // A list drawn under a pointer that has not moved since its press (ours pressed, the ranking drawn
  // where it was) is not hovered: the browser's own pointerover then is no preview.
  if (stillPointer(e)) return;
  if (app.state.step !== APPLICATION || ui.way === "describe") return;
  const el = e.target as HTMLElement;
  const [press, list] = ui.way === "part" ? ["[data-part-app]", ".part-apps"] : ["[data-first-app]", ".app-tiles"];
  const tile = el.closest?.<HTMLElement>(press);
  const named = tile ? (tile.dataset.partApp ?? tile.dataset.firstApp ?? "") : null;
  // Between two tiles the last one stays drawn; away from the tiles, the calm default comes back.
  const id = named ?? (el.closest?.(list) ? ui.preview : "");
  if (id === ui.preview) return;
  ui.preview = id;
  draw.stage();
}

/** The figures typed in the compact table: a range in a box is read as its middle, and the part
 *  is built and brought onto step 1, from which the steps lead on to the results. */
async function quickAdd(): Promise<void> {
  const { state } = app;
  const notes: Record<string, string> = {};
  for (const [key, text] of Object.entries(state.typed)) {
    const mid = typeof text === "string" ? middleOf(text) : null;
    if (mid) {
      state.typed[key] = mid.text;
      notes[key] = mid.note;
    }
  }
  const before = state.devices.length;
  await addTyped();
  Object.assign(ui.typedNotes, notes);
  if (state.devices.length > before && !ui.typedRefused && !Object.keys(ui.typedWrong).length) {
    ui.firstRun = false;
    ui.yourPart = false;
    ui.pasted = "";
  }
  draw.panel(true);
  at<HTMLElement>("#part-first-h")?.focus();
}

/** The first screen's presses, by the data attribute that names each. */
export const FIRST_PRESSES: [string, (el: HTMLElement) => void][] = [
  ["yourPart", openYourPart],
  ["firstApp", firstApp],
  ["firstPickBack", firstPickBack],
  ["firstUse", firstUse],
  ["way", wayPress],
  ["partApp", partApp],
  ["describeGo", () => void describeGo()],
  ["draftBuild", draftBuild],
  ["firstBack", firstBack],
  ["quickAdd", () => void quickAdd()],
];
