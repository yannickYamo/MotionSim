// What the Controller block's door does with a press: a way taken, a family chosen, the user's
// figures used, a datasheet read, Undo. A choice is kept with the design (state.controller), the
// slower answers that hang on it are dropped, and one line says what moved, with Undo.

import { CORES, FPUS, OWN, type ControllerChoice, type ControllerRead, type Fpu } from "../controllerstate";
import { save } from "../state";
import { app, draw, invalidate, ui } from "../store";
import { say } from "./html";
import { readDatasheet, type Read } from "./controllerask";
import { opened, toggleMore, type Way } from "./controllerways";

/** What the door holds between drawings: the way open where it is not the one in use, the figures
 *  being typed, the datasheet read, and the last choice with what Undo puts back. */
export const pick = {
  way: null as Way | null,
  typed: null as Partial<ControllerRead> | null,
  read: null as Read | null,
  reading: "",
  failed: "",
  moved: null as { what: string; now: string; back: ControllerChoice | undefined } | null,
};

/** Back to a first visit's door: for a test, and after a reset. */
export function resetPick(): void {
  Object.assign(pick, { way: null, typed: null, read: null, reading: "", failed: "", moved: null });
  opened.clear();
}

function redraw(focus = ""): void {
  draw.panel(true);
  if (focus) document.querySelector<HTMLElement>(focus)?.focus();
}

/** The controller chosen: kept, what hangs on it dropped, said, with Undo. */
export function choose(next: ControllerChoice | undefined, what: string, focus = ""): void {
  const back = app.state.controller;
  if (JSON.stringify(back ?? null) === JSON.stringify(next ?? null)) return;
  if (next) app.state.controller = next;
  else delete app.state.controller;
  pick.way = null;
  pick.moved = { what, now: JSON.stringify(next ?? null), back };
  ui.unsaved = !save(app.state);
  invalidate("deep");
  say(what);
  redraw(focus);
}

function undo(): void {
  const m = pick.moved;
  if (!m) return;
  pick.moved = null;
  if (m.back) app.state.controller = m.back;
  else delete app.state.controller;
  ui.unsaved = !save(app.state);
  invalidate("deep");
  say("The controller is back as it was.");
  redraw('[data-controller-door] input[name="controller-way"]:checked');
}

const number = (v: string): number | undefined =>
  v.trim() !== "" && Number.isFinite(Number(v)) ? Number(v) : undefined;

/** The figures in the own boxes, as typed. */
function typedNow(): Partial<ControllerRead> {
  const out: Partial<ControllerRead> & Record<string, unknown> = {};
  for (const el of document.querySelectorAll<HTMLInputElement | HTMLSelectElement>("[data-controller-own]")) {
    const key = el.dataset.controllerOwn ?? "";
    out[key] = key === "name" || key === "core" || key === "fpu" ? el.value : number(el.value);
  }
  return out;
}

/** The own figures used, where they make a controller: a known core and a clock above nought. */
function useOwn(): void {
  const t = typedNow();
  pick.typed = t;
  if (!CORES.some(([id]) => id === t.core) || !t.clock_mhz || t.clock_mhz <= 0) {
    say("Give the controller's core and its clock.");
    return redraw("#controller-own-clock_mhz");
  }
  const own: ControllerRead = {
    core: t.core!,
    fpu: FPUS.includes(t.fpu as Fpu) ? (t.fpu as Fpu) : "single",
    clock_mhz: t.clock_mhz,
  };
  for (const k of ["pwm_ns", "adc_bits", "adc_msps"] as const) if (t[k] !== undefined) own[k] = t[k];
  if (t.name?.trim()) own.name = t.name.trim().slice(0, 64);
  pick.typed = null;
  choose({ family: OWN, own }, `Controller: ${own.name ?? "your figures"}.`);
}

/** What was read used as the controller, each figure with its source. */
function useRead(): void {
  const read = pick.read;
  if (!read?.own) return;
  const sources = Object.fromEntries(
    Object.entries(read.fields).flatMap(([k, f]) =>
      f.page !== null && f.line !== null ? [[k, { page: f.page, line: f.line }]] : [],
    ),
  );
  const own = { ...(read.own as unknown as ControllerRead), file: read.file, sources };
  choose({ family: OWN, own }, `Controller: ${own.name ?? read.file}, as its datasheet reads.`);
}

async function readFile(input: HTMLInputElement): Promise<void> {
  const file = input.files?.[0];
  if (!file) return;
  Object.assign(pick, { reading: file.name, failed: "", read: null });
  redraw();
  try {
    pick.read = await readDatasheet(file);
    say(
      `${file.name} read: ${pick.read.missing.length ? "some figures were not found" : "each figure beside its line"}.`,
    );
  } catch (e) {
    const r = e as { reason?: string; fix?: string; message?: string };
    pick.failed = r.reason ? `${r.reason}: ${r.fix}` : String(r.message ?? e);
  }
  pick.reading = "";
  redraw("[data-controller-read]");
}

function onClick(e: Event): void {
  const el = (e.target as HTMLElement).closest?.<HTMLElement>(
    "[data-controller-family], [data-controller-more], [data-controller-use], [data-controller-edit-read], " +
      "[data-controller-undo]",
  );
  if (!el || !el.closest("[data-controller-door]")) return;
  if (el.dataset.controllerMore) return toggleMore(el);
  if (el.dataset.controllerFamily) {
    const name = el.querySelector(".controller-name")?.textContent ?? el.dataset.controllerFamily;
    const id = el.dataset.controllerFamily;
    return choose({ family: id }, `Controller: ${name}.`, `[data-controller-family="${id}"]`);
  }
  if (el.dataset.controllerUse === "own") return useOwn();
  if (el.dataset.controllerUse === "read") return useRead();
  if (el.hasAttribute("data-controller-undo")) return undo();
  pick.typed = (pick.read?.own as Partial<ControllerRead>) ?? null;
  pick.way = "own";
  redraw("#controller-own-name");
}

function onChange(e: Event): void {
  const el = e.target as HTMLInputElement;
  if (!el.closest?.("[data-controller-door]")) return;
  if (el.name === "controller-way") {
    const way = el.value as Way;
    if (way === "keep") return choose(undefined, "Controller: the made-up one, as proposed.", 'input[value="keep"]');
    pick.way = way;
    return redraw(`[data-controller-door] input[value="${way}"]`);
  }
  if (el.hasAttribute("data-controller-read")) void readFile(el);
  else if (el.dataset.controllerOwn) pick.typed = typedNow();
}

let wired = false;

/** The door's presses, listened for once on the page, the first time a door is drawn. */
export function wireController(): void {
  if (wired || typeof document === "undefined") return;
  wired = true;
  document.addEventListener("click", onClick);
  document.addEventListener("change", onChange);
  document.addEventListener("input", (e) => {
    if ((e.target as HTMLElement).closest?.("[data-controller-door] [data-controller-own]")) pick.typed = typedNow();
  });
}
