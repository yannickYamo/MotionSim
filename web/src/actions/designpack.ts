// The Design Pack, taken from the final answer: one zip for the whole product (its datasheet over
// the corners, the parts and their reasons, the magnetics, the C, the board, the bench plan and
// what it rests on), the same press on a drive's results and on a unit's answer.

import { send } from "../api/transport";
import { designOf } from "../designfile";
import { since, startWaiting } from "../elapsed";
import { escape } from "../format";
import { icon } from "../icons";
import type { State } from "../state";
import { app, focused } from "../store";
import { say, spinner } from "../views/html";
import { download } from "./reports";

/** How long the press waits before it says the pack is being made: a quicker answer needs no word. */
export const SLOW_MS = 400;

interface Made {
  name: string;
  base64: string;
  outcome: string;
  manifest: { files: unknown[] };
}

/** What the last pack taken said, for the design it was taken for: said once, under the press. */
const taken = { key: "", said: "" };

// Two words on the face: the results' foot is held to the screen's word budget. Its name for a
// screen reader, and its tooltip, say the whole press. Its mark is not Export's: the two sit side
// by side. While the pack is made its progress and then its finish are inside the press, held at
// its width, so nothing beside it moves.
const WORDS = '<span class="design-pack-words">Design Pack</span>';
const LABEL = `${icon("clipboard")}${WORDS}`;

/** The press. `off`: the answer is not final (kept in its place, not to be pressed). */
export function packPress(_request: unknown, off = false): string {
  return (
    `<button type="button" class="ghost design-pack" data-design-pack${off ? " disabled" : ""} ` +
    `aria-label="Take the Design Pack" title="Take the Design Pack: one zip with the datasheet over its corners, ` +
    `the parts, the magnetics, the C, the board, the bench plan and a manifest to check it by">${LABEL}</button>`
  );
}

/** The line under the row the press sits in: the wait with its seconds, then what the last pack of
 *  this very design said. On its own row, so that what it says moves no press. */
export function packSaid(request: unknown): string {
  const said = taken.key === JSON.stringify(request) ? taken.said : "";
  return `<p class="quiet small design-pack-said" data-design-pack-said aria-live="polite">${escape(said)}</p>`;
}

/** The drive on the page as the pack is asked for: its design, each part by the id the engine
 *  knows it by, and the application its load is of. */
export function drivePackRequest(state: State): Record<string, unknown> {
  const lead = focused()?.id;
  const known = new Set([...state.devices, lead ?? "", state.conditions.fe_device || ""]);
  const design = designOf(state, known, lead);
  const kind = state.loadPicked || state.loadKind;
  return kind ? { ...design, load_kind: kind } : design;
}

/** The unit on the page as the pack is asked for. */
export const unitPackRequest = (unit: unknown): Record<string, unknown> => ({ unit });

function bytesOf(base64: string): Uint8Array<ArrayBuffer> {
  const raw = atob(base64);
  const out = new Uint8Array(raw.length);
  for (let k = 0; k < raw.length; k++) out[k] = raw.charCodeAt(k);
  return out;
}

/** ms the press shows the pack saved (a check, and how many files) before it is the press again. */
export const SAVED_MS = 2400;

/** The pack's seven parts in its lead, ticked in one after another once it is saved. */
function tickParts(): void {
  const lead = document.querySelector<HTMLElement>("#pack-place-lead");
  if (!lead) return;
  lead.classList.remove("is-ticked");
  void lead.offsetWidth; // the stagger runs again for a second pack
  lead.classList.add("is-ticked");
}

/** The pack made and saved, its progress inside the press: past SLOW_MS a turning mark and the
 *  seconds; then a check with how many files it holds, while its parts tick in, and the press
 *  again. It is not pressed twice while it waits, and keeps its width throughout. */
export async function takePack(el: HTMLElement, request: unknown): Promise<void> {
  if (el.hasAttribute("aria-busy")) return;
  const key = JSON.stringify(request);
  const said = document.querySelector<HTMLElement>("[data-design-pack-said]");
  el.setAttribute("aria-busy", "true");
  if (said) said.textContent = "";
  const face = el.innerHTML;
  // Its width held, so the words inside it change and nothing beside it moves.
  el.style.minWidth = `${el.getBoundingClientRect().width}px`;
  const t0 = startWaiting();
  const slow = setTimeout(() => (el.innerHTML = `${spinner}<span>Making the pack, ${since(t0)}</span>`), SLOW_MS);
  let files = 0;
  let line = "";
  try {
    const made = await send<Made>("/api/pack", request);
    download(new Blob([bytesOf(made.base64)], { type: "application/zip" }), made.name);
    files = made.manifest.files.length + 1;
    taken.said = `Saved ${made.name}: ${files} files; the design ${made.outcome}.`;
    line = `${made.name} · the design ${made.outcome}`;
  } catch (err) {
    taken.said = `Not made: ${err instanceof Error ? err.message : String(err)}`;
  } finally {
    clearTimeout(slow);
    taken.key = key;
    el.removeAttribute("aria-busy");
    // The press says it is saved, and how many files; the line under it, the file's name.
    if (said) said.textContent = line || taken.said;
    say(taken.said);
  }
  if (!files) {
    el.innerHTML = face;
    el.style.minWidth = "";
    return;
  }
  el.innerHTML =
    `<span class="t-success-check" data-state="in" aria-hidden="true">${icon("check")}</span>` +
    `<span>Saved · ${files} files</span>`;
  tickParts();
  setTimeout(() => {
    if (!el.isConnected || el.hasAttribute("aria-busy")) return;
    el.innerHTML = face;
    el.style.minWidth = "";
  }, SAVED_MS);
}

/** The press on the page: the design the step on screen is of, the unit while it is on. */
export function designPack(el: HTMLElement): void {
  const unit = app.state.unit;
  void takePack(el, unit ? unitPackRequest(unit) : drivePackRequest(app.state));
}
